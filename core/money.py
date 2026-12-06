"""Read-only calculations over owned financial snapshots."""

from collections import defaultdict
from collections.abc import Callable, Iterable
from datetime import date, datetime, timedelta
from decimal import Decimal, localcontext
from typing import Annotated, Literal, Self, TypeVar
from uuid import UUID

from pydantic import AwareDatetime, Field, StringConstraints, model_validator

from .development import Snapshot
from .federation.broker import DataBroker
from .federation.schemas import (
    AccountBalance,
    CashFlowKind,
    Contract,
    Currency,
    Holding,
    Nonnegative,
    PriceQuote,
    RecordFilter,
    SourceKind,
    Transaction,
)
from .federation.source import Source

ZERO = Decimal(0)
CENT = Decimal("0.01")
Month = Annotated[
    str, StringConstraints(pattern=r"^(?:19[0-9]{2}|20[0-9]{2}|21[0-9]{2})-(?:0[1-9]|1[0-2])$")
]
T = TypeVar("T", bound=Contract)
Scenario = Literal["conservative", "expected", "optimistic"]
Rate = Annotated[Decimal, Field(ge=-95, le=60, max_digits=5, decimal_places=2)]


def total(items: Iterable[Decimal]) -> Decimal:
    return sum(items, ZERO)


def folded(label: str) -> str:
    return " ".join(label.casefold().split())


def month_offset(day: date, offset: int) -> date:
    year, month = divmod(day.year * 12 + day.month - 1 + offset, 12)
    return date(year, month + 1, 1)


class MoneyQuery(Contract):
    currency: Currency | None = None
    month: Month | None = None


class FinancialSnapshot[T: Contract](Snapshot[T]):
    kind: SourceKind


def combined_sources(items: Iterable[Source]) -> list[Source]:
    sources: dict[str, Source] = {}
    for source in items:
        previous = sources.get(source.name)
        if previous is None:
            sources[source.name] = source.model_copy(update={"url": None})
            continue
        worst = max(
            (previous, source),
            key=lambda item: (
                item.freshness == "stale",
                item.freshness == "aging",
                item.age_seconds,
            ),
        )
        sources[source.name] = worst.model_copy(
            update={"conflict": previous.conflict or source.conflict, "url": None}
        )
    return sorted(sources.values(), key=lambda item: item.name)


class BalanceLine(AccountBalance):
    source: Source


class Balances(Contract):
    net_worth: Decimal | None
    assets: Decimal | None
    liabilities: Decimal | None
    accounts: list[BalanceLine]
    sources: list[Source]


class Activity(Transaction):
    id: UUID
    classification: CashFlowKind
    source: Source


FLOW_CATEGORIES: dict[str, CashFlowKind] = {
    "transfer": "transfer",
    "transfers": "transfer",
    "internal transfer": "transfer",
    "credit card payment": "transfer",
    "card payment": "transfer",
    "payments and transfers": "transfer",
    "contribution": "contribution",
    "investment contribution": "contribution",
    "withdrawal": "withdrawal",
    "investment withdrawal": "withdrawal",
    "refund": "refund",
    "refunds": "refund",
}


def classify(record: Transaction) -> CashFlowKind:
    if record.flow is not None:
        return record.flow
    category = folded(record.category or "")
    if category in FLOW_CATEGORIES:
        return FLOW_CATEGORIES[category]
    label = folded(record.description)
    if label.startswith(
        (
            "transfer to ",
            "transfer from ",
            "internal transfer",
            "credit card payment",
            "card payment",
        )
    ):
        return "transfer"
    if record.amount > ZERO and label.startswith(("refund ", "refund:", "refund-")):
        return "refund"
    return "income" if record.amount >= ZERO else "expense"


class Spending(Contract):
    category: str
    amount: Decimal
    sources: list[Source]


class CashMonth(Contract):
    month: str
    transactions: int
    income: Decimal
    spending: Decimal
    net: Decimal
    savings_rate: Decimal | None
    net_contributions: Decimal
    transfers: int
    sources: list[Source]


def contribution(record: Activity) -> Decimal:
    if record.classification == "contribution":
        return abs(record.amount)
    if record.classification == "withdrawal":
        return -abs(record.amount)
    return ZERO


def month_summary(month: date, rows: list[Activity]) -> tuple[CashMonth, list[Spending]]:
    income = total(item.amount for item in rows if item.classification == "income")
    expense = -total(item.amount for item in rows if item.classification in ("expense", "refund"))
    net = income - expense
    buckets: defaultdict[str, list[Activity]] = defaultdict(list)
    for row in rows:
        if row.classification in ("expense", "refund"):
            buckets[row.category or "Uncategorized"].append(row)
    spending = [
        Spending(
            category=label,
            amount=-total(item.amount for item in bucket),
            sources=combined_sources(item.source for item in bucket),
        )
        for label, bucket in buckets.items()
    ]
    return CashMonth(
        month=month.strftime("%Y-%m"),
        transactions=len(rows),
        income=income,
        spending=expense,
        net=net,
        savings_rate=(net * 100 / income).quantize(CENT) if income > ZERO else None,
        net_contributions=total(map(contribution, rows)),
        transfers=sum(item.classification == "transfer" for item in rows),
        sources=combined_sources(item.source for item in rows),
    ), sorted(spending, key=lambda item: (-item.amount, item.category.casefold()))


class Subscription(Contract):
    merchant: str
    account: str
    cadence: Literal["monthly", "annual", "unconfirmed"]
    latest_amount: Decimal
    latest_on: date
    charges: int
    flagged: bool
    sources: list[Source]


def subscription_candidates(rows: list[Activity], through: date) -> list[Subscription]:
    groups: defaultdict[tuple[str, str], list[Activity]] = defaultdict(list)
    for row in rows:
        if (
            row.classification == "expense"
            and row.amount < ZERO
            and through - timedelta(days=420) <= row.posted_at.date() <= through
        ):
            groups[folded(row.account_label), folded(row.description)].append(row)
    output = []
    for group in groups.values():
        ordered = sorted(group, key=lambda item: item.posted_at)
        latest = ordered[-1]
        recent = ordered[-3:]
        gaps = [
            (right.posted_at.date() - left.posted_at.date()).days
            for left, right in zip(recent, recent[1:])
        ]
        values = [abs(item.amount) for item in recent]
        similar = max(values) - min(values) <= max(Decimal(2), max(values) / 10)
        cadence: Literal["monthly", "annual", "unconfirmed"] = "unconfirmed"
        if (
            similar
            and len(gaps) == 2
            and all(25 <= gap <= 37 for gap in gaps)
            and (through - latest.posted_at.date()).days <= 55
        ):
            cadence = "monthly"
        elif similar and len(gaps) == 1 and 320 <= gaps[0] <= 410:
            cadence = "annual"
        flagged = any(
            folded(item.category or "") in ("subscription", "subscriptions") for item in ordered
        )
        if flagged or cadence != "unconfirmed":
            output.append(
                Subscription(
                    merchant=latest.description,
                    account=latest.account_label,
                    cadence=cadence,
                    latest_amount=abs(latest.amount),
                    latest_on=latest.posted_at.date(),
                    charges=len(ordered),
                    flagged=flagged,
                    sources=combined_sources(item.source for item in ordered),
                )
            )
    return sorted(output, key=lambda item: (item.latest_on, item.latest_amount), reverse=True)[:40]


class Position(Contract):
    account: str
    symbol: str
    quantity: Decimal
    value: Decimal | None
    valuation: Literal["quote", "statement", "unpriced"]
    holding_source: Source
    quote_source: Source | None = None
    quoted_at: AwareDatetime | None = None


class Allocation(Contract):
    symbol: str
    value: Decimal
    percentage: Decimal | None
    sources: list[Source]


class Contributions(Contract):
    net: Decimal
    entries: int
    sources: list[Source]


class Investments(Contract):
    valued_total: Decimal | None
    unpriced: int
    positions: list[Position]
    allocation: list[Allocation]
    contributions: Contributions
    sources: list[Source]


class MoneyReport(Contract):
    currency: Currency
    currencies: list[Currency]
    month: Month
    timezone: str
    balances: Balances
    cash: CashMonth
    trend: list[CashMonth]
    spending: list[Spending]
    activity: list[Activity]
    subscriptions: list[Subscription]
    investments: Investments


def as_of(item: FinancialSnapshot[T]) -> datetime:
    return (
        item.payload.quoted_at if isinstance(item.payload, PriceQuote) else item.source.observed_at
    )


class Money:
    def __init__(self, broker: DataBroker):
        self.broker = broker

    def feed(self, kind: str, schema: type[T]) -> list[FinancialSnapshot[T]]:
        rows = self.broker.read(
            kind,
            RecordFilter(),
            limit=None,
            all_candidates=True,
            remember=True,
        )
        items = []
        for row in rows:
            source = Source.imported(row)
            value = schema.model_validate(row["payload"])
            items.append(
                FinancialSnapshot(id=row["id"], kind=row["source"], payload=value, source=source)
            )
        return items

    def source_rank(self, kind: str, source: SourceKind) -> int:
        order = self.broker.policy.priority(kind)
        return order.index(source) if source in order else len(order)

    def latest(
        self,
        records: list[FinancialSnapshot[T]],
        key: Callable[[T], tuple[str, ...]],
        kind: str,
    ) -> list[FinancialSnapshot[T]]:
        groups: defaultdict[tuple[str, ...], list[FinancialSnapshot[T]]] = defaultdict(list)
        for entry in records:
            groups[key(entry.payload)].append(entry)
        winners = []
        for group in groups.values():
            preferred = min(
                group,
                key=lambda item: (
                    -as_of(item).timestamp(),
                    self.source_rank(kind, item.kind),
                    -item.source.fetched_at.timestamp(),
                    str(item.id),
                ),
            )
            if len(group) > 1:
                field = {
                    "account_balance": "balance",
                    "holding": "quantity",
                    "price_quote": "price",
                }[kind]
                amount = Decimal(str(preferred.payload.model_dump()[field]))
                fraction = Decimal(str(self.broker.policy.rule(kind).conflict_fraction))
                for other in group:
                    if as_of(other) != as_of(preferred) or other.id == preferred.id:
                        continue
                    comparison = Decimal(str(other.payload.model_dump()[field]))
                    if (
                        abs(amount - comparison)
                        > max(abs(amount), abs(comparison), CENT) * fraction
                    ):
                        preferred = preferred.model_copy(
                            update={
                                "source": preferred.source.model_copy(update={"conflict": True})
                            }
                        )
                        break
            winners.append(preferred)
        return winners

    def activity(
        self, records: list[FinancialSnapshot[Transaction]], now: datetime
    ) -> list[Activity]:
        grouped: defaultdict[
            tuple[str, str, date, Decimal, str],
            dict[tuple[str, str | None], list[FinancialSnapshot[Transaction]]],
        ] = defaultdict(dict)
        for record in records:
            item = record.payload
            when = item.posted_at.astimezone(now.tzinfo)
            if when > now:
                continue
            key = (
                folded(item.account_label),
                item.currency,
                when.date(),
                item.amount,
                folded(item.description),
            )
            grouped[key].setdefault((record.source.name, record.source.app), []).append(record)
        output = []
        for by_source in grouped.values():
            for group in by_source.values():
                group.sort(key=lambda item: (item.payload.posted_at, str(item.id)))
            largest = max(map(len, by_source.values()))
            for index in range(largest):
                candidates = [items[index] for items in by_source.values() if index < len(items)]
                winner = min(
                    candidates,
                    key=lambda item: (
                        self.source_rank("transaction", item.kind),
                        -item.source.fetched_at.timestamp(),
                        str(item.id),
                    ),
                )
                value = winner.payload
                output.append(
                    Activity(
                        **value.model_dump(exclude={"posted_at"}),
                        id=winner.id,
                        posted_at=value.posted_at.astimezone(now.tzinfo),
                        classification=classify(value),
                        source=winner.source,
                    )
                )
        return sorted(output, key=lambda item: (item.posted_at, str(item.id)), reverse=True)

    def report(self, query: MoneyQuery, now: datetime, zone: str) -> MoneyReport:
        balances = self.feed("account_balance", AccountBalance)
        activity = self.feed("transaction", Transaction)
        holdings = self.feed("holding", Holding)
        quotes = self.feed("price_quote", PriceQuote)
        currencies = sorted({record.payload.currency for record in balances + activity + holdings})
        currency = query.currency or (
            "USD" if "USD" in currencies or not currencies else currencies[0]
        )
        month = (
            date.fromisoformat(query.month + "-01") if query.month else now.date().replace(day=1)
        )
        money = self.latest(
            [record for record in balances if record.payload.currency == currency],
            lambda item: (folded(item.account_label),),
            "account_balance",
        )
        accounts = sorted(
            [BalanceLine(**record.payload.model_dump(), source=record.source) for record in money],
            key=lambda item: item.account_label.casefold(),
        )
        rows = self.activity(
            [entry for entry in activity if entry.payload.currency == currency], now
        )
        selected = [row for row in rows if row.posted_at.date().replace(day=1) == month]
        cash, spending = month_summary(month, selected)
        monthly: defaultdict[date, list[Activity]] = defaultdict(list)
        for row in rows:
            monthly[row.posted_at.date().replace(day=1)].append(row)
        trend_months = [month_offset(month, offset) for offset in range(-5, 1)]
        trend = [month_summary(day, monthly[day])[0] for day in trend_months]
        summary = self.investments(
            [item for item in holdings if item.payload.currency == currency],
            [item for item in quotes if item.payload.currency == currency],
            rows,
        )
        return MoneyReport(
            currency=currency,
            currencies=currencies,
            month=month.strftime("%Y-%m"),
            timezone=zone,
            balances=Balances(
                net_worth=total(row.balance for row in accounts) if accounts else None,
                assets=total(row.balance for row in accounts if row.balance > ZERO)
                if accounts
                else None,
                liabilities=-total(row.balance for row in accounts if row.balance < ZERO)
                if accounts
                else None,
                accounts=accounts,
                sources=combined_sources(row.source for row in accounts),
            ),
            cash=cash,
            trend=trend,
            spending=spending,
            activity=selected[:100],
            subscriptions=subscription_candidates(
                rows, min(now.date(), month_offset(month, 1) - timedelta(days=1))
            ),
            investments=summary,
        )

    def investments(
        self,
        holdings: list[FinancialSnapshot[Holding]],
        quotes: list[FinancialSnapshot[PriceQuote]],
        rows: list[Activity],
    ) -> Investments:
        positions: list[Position] = []
        valuation_quotes = {
            item.payload.symbol.upper(): item
            for item in self.latest(quotes, lambda value: (value.symbol.upper(),), "price_quote")
        }
        for entry in self.latest(
            holdings, lambda item: (folded(item.account_label), item.symbol.upper()), "holding"
        ):
            item = entry.payload
            if item.quantity <= ZERO:
                continue
            quote = valuation_quotes.get(item.symbol.upper())
            selected = quote if quote and quote.source.current else None
            if selected is None and item.value is None:
                selected = quote
            value = item.quantity * selected.payload.price if selected else item.value
            positions.append(
                Position(
                    account=item.account_label,
                    symbol=item.symbol.upper(),
                    quantity=item.quantity,
                    value=value,
                    valuation="quote"
                    if selected
                    else "statement"
                    if value is not None
                    else "unpriced",
                    holding_source=entry.source,
                    quote_source=selected.source if selected else None,
                    quoted_at=selected.payload.quoted_at if selected else None,
                )
            )
        values = [item for item in positions if item.value is not None]
        total_value = total(item.value for item in values if item.value is not None)
        groups: defaultdict[str, list[Position]] = defaultdict(list)
        for position in values:
            groups[position.symbol].append(position)
        allocations = []
        for symbol, group in groups.items():
            value = total(item.value for item in group if item.value is not None)
            allocations.append(
                Allocation(
                    symbol=symbol,
                    value=value,
                    percentage=(value * 100 / total_value).quantize(CENT)
                    if total_value > ZERO
                    else None,
                    sources=self.position_sources(group),
                )
            )
        transfers = [row for row in rows if row.classification in ("contribution", "withdrawal")]
        return Investments(
            valued_total=total_value if values else None,
            unpriced=len(positions) - len(values),
            positions=sorted(positions, key=lambda item: (item.symbol, item.account.casefold())),
            allocation=sorted(allocations, key=lambda item: (-item.value, item.symbol)),
            contributions=Contributions(
                net=total(map(contribution, transfers)),
                entries=len(transfers),
                sources=combined_sources(row.source for row in transfers),
            ),
            sources=self.position_sources(positions),
        )

    @staticmethod
    def position_sources(rows: list[Position]) -> list[Source]:
        return combined_sources(
            source
            for row in rows
            for source in (row.holding_source, row.quote_source)
            if source is not None
        )


class ProjectionInput(Contract):
    currency: Currency = "USD"
    starting_value: Nonnegative
    monthly_contribution: Nonnegative
    years: Annotated[int, Field(strict=True, ge=1, le=60)]
    conservative: Rate
    expected: Rate
    optimistic: Rate

    @model_validator(mode="after")
    def ordered_rates(self) -> Self:
        if not self.conservative <= self.expected <= self.optimistic:
            raise ValueError("Enter annual returns in conservative-to-optimistic order.")
        return self


class ProjectionPoint(Contract):
    year: int
    paid_in: Decimal
    conservative: Decimal
    expected: Decimal
    optimistic: Decimal


class Projection(Contract):
    assumptions: ProjectionInput
    points: list[ProjectionPoint]
    calculated_at: AwareDatetime


def project(value: ProjectionInput, now: datetime) -> Projection:
    with localcontext() as digits:
        digits.prec = 60
        rates = (value.conservative, value.expected, value.optimistic)
        multipliers = [(Decimal(1) + rate / 100) ** (Decimal(1) / 12) for rate in rates]
        balances = [value.starting_value] * 3
        total_paid = value.starting_value
        points = [
            ProjectionPoint(
                year=0,
                paid_in=total_paid,
                conservative=total_paid,
                expected=total_paid,
                optimistic=total_paid,
            )
        ]
        for year in range(1, value.years + 1):
            for _ in range(12):
                balances = [
                    current * multiplier + value.monthly_contribution
                    for current, multiplier in zip(balances, multipliers, strict=True)
                ]
                total_paid += value.monthly_contribution
            points.append(
                ProjectionPoint(
                    year=year,
                    paid_in=total_paid.quantize(CENT),
                    conservative=balances[0].quantize(CENT),
                    expected=balances[1].quantize(CENT),
                    optimistic=balances[2].quantize(CENT),
                )
            )
    return Projection(assumptions=value, points=points, calculated_at=now)
