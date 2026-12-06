"""Normalize owner-selected CSV and OFX statements without staging raw files."""

import csv
import html
import io
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone, tzinfo
from decimal import Decimal, InvalidOperation
from typing import Annotated, Literal
from uuid import NAMESPACE_URL, uuid5

from pydantic import StringConstraints, ValidationError

from .federation.broker import hash_key
from .federation.privacy import SensitiveData, canonical, check_sensitive
from .federation.schemas import (
    SPECS,
    AccountBalance,
    Contract,
    Currency,
    Holding,
    Label,
    PriceQuote,
    Transaction,
)
from .money import folded

MAX_ROWS = 3000
MoneyKind = Literal["transaction", "account_balance", "holding", "price_quote"]
FileFormat = Literal["csv", "ofx"]


class StatementError(ValueError):
    """A statement validation error without the original account data."""


class StatementUpload(Contract):
    format: FileFormat
    record_type: MoneyKind = "transaction"
    content: Annotated[str, StringConstraints(strict=True, min_length=1, max_length=1_500_000)]
    account_label: Label | None = None
    currency: Currency = "USD"
    as_of: date | None = None


class StatementCommit(StatementUpload):
    approval: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{30,600}$")]


@dataclass(frozen=True)
class StatementRow:
    kind: MoneyKind
    observed: datetime
    payload: Transaction | AccountBalance | Holding | PriceQuote
    reference: str | None = None


DECIMAL_TEXT = re.compile(r"^[+-]?(?:\d+|\d{1,3}(?:,\d{3})+)(?:\.\d{1,6})?$", re.ASCII)
CSV_HEADERS = {
    "date": "date",
    "postingdate": "date",
    "postedat": "date",
    "transactiondate": "date",
    "asof": "date",
    "observedat": "date",
    "quotedat": "date",
    "description": "description",
    "name": "description",
    "details": "description",
    "memo": "description",
    "amount": "amount",
    "transactionamount": "amount",
    "netamount": "amount",
    "debit": "debit",
    "debitamount": "debit",
    "withdrawal": "debit",
    "credit": "credit",
    "creditamount": "credit",
    "deposit": "credit",
    "category": "category",
    "flow": "flow",
    "currency": "currency",
    "currencycode": "currency",
    "account": "account",
    "accountlabel": "account",
    "accountnickname": "account",
    "transactionid": "reference",
    "fitid": "reference",
    "id": "reference",
    "balance": "balance",
    "accountbalance": "balance",
    "symbol": "symbol",
    "ticker": "symbol",
    "quantity": "quantity",
    "shares": "quantity",
    "value": "value",
    "marketvalue": "value",
    "price": "price",
}
OFX_STATEMENT = re.compile(r"<(STMTRS|CCSTMTRS)>\s*(.*?)</\1\s*>", re.I | re.S)
OFX_TRANSACTION = re.compile(r"<STMTTRN>\s*(.*?)</STMTTRN\s*>", re.I | re.S)
OFX_LEDGER = re.compile(r"<LEDGERBAL>\s*(.*?)</LEDGERBAL\s*>", re.I | re.S)
OFX_TIMESTAMP = re.compile(r"^(\d{8})(\d{6})?(?:\.\d+)?(?:\[([+-]?\d+(?:\.\d+)?)(?::[^\]]+)?\])?$")
OFX_PRIVATE = re.compile(
    r"<!DOCTYPE|<!ENTITY|<\s*(?:USERPASS|USERKEY|USERTOKEN|PASSWORD|APPKEY|AUTHTOKEN)\b", re.I
)


def decimal_value(value: str) -> Decimal:
    text = value.strip()
    if len(text) > 80:
        raise StatementError("Use bounded signed decimal amounts.")
    if text.startswith("(") and text.endswith(")"):
        text = "-" + text[1:-1].strip()
    if text.endswith("-"):
        text = "-" + text[:-1].strip()
    text = text.replace("$", "").strip()
    if not DECIMAL_TEXT.fullmatch(text):
        raise StatementError("Use signed decimal amounts with an optional thousands separator.")
    try:
        return Decimal(text.replace(",", ""))
    except InvalidOperation as exc:
        raise StatementError("Use valid decimal amounts.") from exc


def dated(value: str, zone: tzinfo) -> datetime:
    try:
        stamp = datetime.fromisoformat(value)
    except ValueError:
        try:
            stamp = datetime.strptime(value, "%m/%d/%Y")
        except ValueError as exc:
            raise StatementError("Use ISO dates or MM/DD/YYYY.") from exc
    return stamp if stamp.tzinfo else stamp.replace(tzinfo=zone)


def ofx_date(value: str, zone: tzinfo) -> datetime:
    match = OFX_TIMESTAMP.fullmatch(value)
    if not match:
        raise StatementError("The OFX statement contains an unsupported date.")
    try:
        stamp = datetime.strptime(match[1] + (match[2] or "000000"), "%Y%m%d%H%M%S")
        offset = timezone(timedelta(hours=float(match[3]))) if match[3] else zone
        return stamp.replace(tzinfo=offset)
    except (ValueError, OverflowError) as exc:
        raise StatementError("The OFX statement contains an invalid date.") from exc


def csv_statement(upload: StatementUpload, zone: tzinfo) -> list[StatementRow]:
    rows = csv.reader(io.StringIO(upload.content.lstrip("\ufeff"), newline=""), strict=True)
    try:
        raw_headers = next(rows, [])
        keys = [CSV_HEADERS.get(re.sub(r"[^a-z0-9]", "", name.casefold())) for name in raw_headers]
        recognized = [key for key in keys if key]
        if len(recognized) != len(set(recognized)):
            raise StatementError("Use one column for each supported field.")
        if not recognized or len(raw_headers) > 80:
            raise StatementError("Use the statement column names in the Money guide.")
        output: list[StatementRow] = []
        for index, values in enumerate(rows, start=2):
            if not any(value.strip() for value in values):
                continue
            if len(output) >= MAX_ROWS:
                raise StatementError(
                    f"Split this statement into files with at most {MAX_ROWS} rows."
                )
            if len(values) != len(keys):
                raise StatementError(
                    f"CSV row {index} has a different number of columns than its header."
                )
            fields = {
                key: value.strip()
                for key, value in zip(keys, values, strict=True)
                if key and value.strip()
            }
            try:
                output.append(csv_row(upload, fields, zone))
            except (StatementError, ValidationError) as exc:
                detail = (
                    str(exc)
                    if isinstance(exc, StatementError)
                    else "Check the required fields and formats."
                )
                raise StatementError(f"CSV row {index}. {detail}") from None
        return output
    except csv.Error as exc:
        raise StatementError("The CSV file contains malformed quoted fields.") from exc


def csv_row(upload: StatementUpload, fields: dict[str, str], zone: tzinfo) -> StatementRow:
    kind = upload.record_type
    account = fields.get("account") or upload.account_label
    currency = fields.get("currency", upload.currency).upper()
    raw_date = fields.get("date")
    if raw_date:
        when = dated(raw_date, zone)
    elif kind != "transaction" and upload.as_of:
        when = datetime.combine(upload.as_of, datetime.min.time(), zone)
    else:
        raise StatementError(
            "Give each record a date or choose the statement date for your snapshot."
        )
    if kind != "price_quote" and not account:
        raise StatementError("Give the account a consistent nickname.")
    match kind:
        case "transaction":
            if "amount" in fields:
                value = decimal_value(fields["amount"])
            elif "credit" in fields or "debit" in fields:
                value = abs(decimal_value(fields.get("credit", "0"))) - abs(
                    decimal_value(fields.get("debit", "0"))
                )
            else:
                raise StatementError("Supply Amount or Debit and Credit columns.")
            payload = Transaction.model_validate(
                {
                    "account_label": account,
                    "currency": currency,
                    "posted_at": when,
                    "description": fields.get("description"),
                    "amount": value,
                    "category": fields.get("category"),
                    "flow": fields.get("flow", "").lower() or None,
                }
            )
            return StatementRow(kind, when, payload, fields.get("reference"))
        case "account_balance":
            if "balance" not in fields:
                raise StatementError("Include a signed Balance column.")
            return StatementRow(
                kind,
                when,
                AccountBalance.model_validate(
                    {
                        "account_label": account,
                        "currency": currency,
                        "balance": decimal_value(fields["balance"]),
                    }
                ),
            )
        case "holding":
            if "quantity" not in fields:
                raise StatementError("Include Symbol and Quantity columns for holdings.")
            return StatementRow(
                kind,
                when,
                Holding.model_validate(
                    {
                        "account_label": account,
                        "currency": currency,
                        "symbol": fields.get("symbol", "").upper(),
                        "quantity": decimal_value(fields["quantity"]),
                        "value": decimal_value(fields["value"]) if "value" in fields else None,
                    }
                ),
            )
        case "price_quote":
            if "price" not in fields:
                raise StatementError("Include Symbol and Price columns for quotes.")
            return StatementRow(
                kind,
                when,
                PriceQuote.model_validate(
                    {
                        "currency": currency,
                        "symbol": fields.get("symbol", "").upper(),
                        "price": decimal_value(fields["price"]),
                        "quoted_at": when,
                    }
                ),
            )


def ofx_field(text: str, tag: str) -> str:
    match = re.search(rf"<{tag}>\s*([^<\r\n]+)", text, re.I)
    return html.unescape(match[1].strip()) if match else ""


def ofx_statement(upload: StatementUpload, zone: tzinfo) -> list[StatementRow]:
    if OFX_PRIVATE.search(upload.content):
        raise StatementError("Use a downloaded statement export with credentials removed.")
    statements = OFX_STATEMENT.findall(upload.content)
    if len(statements) != 1:
        raise StatementError("Choose one bank or credit card OFX statement for this account.")
    account = upload.account_label
    if account is None:
        raise StatementError("Give this account a nickname.")
    statement_type, text = statements[0]
    currency = (ofx_field(text, "CURDEF") or upload.currency).upper()
    output = []
    for index, match in enumerate(OFX_TRANSACTION.finditer(text), start=1):
        if index > MAX_ROWS:
            raise StatementError(f"Import at most {MAX_ROWS} transactions in a statement.")
        entry = match[1]
        try:
            posted = ofx_date(ofx_field(entry, "DTPOSTED"), zone)
            transaction = Transaction.model_validate(
                {
                    "account_label": account,
                    "currency": currency,
                    "posted_at": posted,
                    "description": ofx_field(entry, "NAME")
                    or ofx_field(entry, "MEMO")
                    or "Statement transaction",
                    "amount": decimal_value(ofx_field(entry, "TRNAMT")),
                    "flow": "transfer" if ofx_field(entry, "TRNTYPE").upper() == "XFER" else None,
                }
            )
            output.append(
                StatementRow("transaction", posted, transaction, ofx_field(entry, "FITID") or None)
            )
        except (StatementError, ValidationError):
            raise StatementError(
                f"Check the date, description, and amount on OFX transaction {index}."
            ) from None
    ledger = OFX_LEDGER.search(text)
    if ledger:
        try:
            value = decimal_value(ofx_field(ledger[1], "BALAMT"))
            when = ofx_date(ofx_field(ledger[1], "DTASOF"), zone)
            output.append(
                StatementRow(
                    "account_balance",
                    when,
                    AccountBalance(
                        account_label=account,
                        currency=currency,
                        balance=-abs(value) if statement_type.upper() == "CCSTMTRS" else value,
                    ),
                )
            )
        except (StatementError, ValidationError):
            raise StatementError(
                "Check the date and signed ledger balance in the OFX export."
            ) from None
    return output


def statement_records(upload: StatementUpload, now: datetime) -> list[dict[str, object]]:
    zone = now.tzinfo or timezone.utc
    rows = csv_statement(upload, zone) if upload.format == "csv" else ofx_statement(upload, zone)
    if not rows:
        raise StatementError("The statement has no importable records.")
    counts: Counter[str] = Counter()
    records = []
    for index, row in enumerate(rows, start=1):
        if row.observed > now:
            raise StatementError(
                f"Record {index} has a future date. Check the statement time and timezone."
            )
        value = row.payload
        fields = value.model_dump(mode="json")
        if not isinstance(value, PriceQuote) and re.fullmatch(
            r"[0-9][0-9 -]{5,}", value.account_label
        ):
            raise StatementError(f"Record {index} needs an account nickname.")
        try:
            check_sensitive(fields)
        except SensitiveData:
            raise StatementError(
                f"Record {index} contains restricted data. Use a nickname and a clean description."
            ) from None
        identity = [row.kind, value.currency]
        if not isinstance(value, PriceQuote):
            identity.append(folded(value.account_label))
        if isinstance(value, (Holding, PriceQuote)):
            identity.append(value.symbol.upper())
        if isinstance(value, Transaction):
            if row.reference:
                identity.append(hash_key(row.reference))
            else:
                identity.extend(
                    [
                        value.posted_at.astimezone(zone).date().isoformat(),
                        str(value.amount.normalize()),
                        folded(value.description),
                    ]
                )
        logical = hash_key(canonical(identity).decode())
        counts[logical] += 1
        suffix = (
            f":{counts[logical]}" if isinstance(value, Transaction) and not row.reference else ""
        )
        key = "money:" + logical + suffix
        observed = row.observed.astimezone(timezone.utc).isoformat()
        fetched = now.astimezone(timezone.utc).isoformat()
        event = uuid5(NAMESPACE_URL, hash_key(canonical([key, observed, fetched, fields]).decode()))
        records.append(
            {
                "id": str(event),
                "source": "file",
                "type": row.kind,
                "domain": SPECS[row.kind].domain,
                "payload": fields,
                "observed_at": observed,
                "fetched_at": fetched,
                "confidence": 1.0,
                "provenance": {"app": upload.format.upper() + " statement"},
                "dedupe_key": key,
            }
        )
    return records
