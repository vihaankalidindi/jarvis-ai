# Private Money Dashboard

Open **Money** in the signed-in dashboard. It uses read-only snapshots from Muse or statements you upload. Reports, goals, projections, and alerts run on your Jarvis server.

## Run on your Mac

From the Jarvis checkout, use the same data directory, authenticator, and Tailscale settings as your existing dashboard. Initialize the encrypted bridge store if this is your first time using it. The command creates or reuses the bridge key in Mac Keychain. [Dashboard setup](DASHBOARD.md) · [Bridge setup](MUSE_SETUP.md)

```sh
uv sync --locked --extra memory --extra bridge --extra planning
npm --prefix web ci
npm --prefix web run build
test -f config/jarvis.local.toml || cp config/jarvis.example.toml config/jarvis.local.toml
export JARVIS_CONFIG=config/jarvis.local.toml
uv run --no-sync python -m server.muse_setup init
JARVIS_DASHBOARD=1 JARVIS_MUSE=1 uv run --no-sync python -m server
```

Open `http://127.0.0.1:8765` on the Mac or your existing private Tailscale address on the iPhone. File imports work with the local bridge store and no Muse account enrollment. The Money calculations work while Ollama is stopped.

## Import your statements

In **Money → Import**, choose a CSV, OFX, or QFX file from your own accounts. Use a consistent nickname for each account across imports. Jarvis shows a sample and the record counts before you select **Import reviewed statement**.

| CSV records | Columns |
| --- | --- |
| Transactions | `Date`, `Description`, and signed `Amount` or separate `Debit` and `Credit`. Optional `Category`, `Flow`, and a stable `Transaction ID`. |
| Balances | `Balance` and `Date`. Enter debt as a negative balance. |
| Holdings | `Symbol`, `Quantity`, `Date`, and optional `Value`. Use zero quantity to record a closed holding. |
| Quotes | `Symbol`, `Price`, and `Date` with the actual quote timestamp. |

For balances, holdings, and quotes, you can pick a statement date in the form when your file has no date column. Use the form's account nickname and default currency or provide `Account Label` and `Currency` columns. Dates can be ISO 8601 or U.S. month/day/year. Each import supports up to 3,000 transaction or CSV rows and 1.5 MB in the dashboard.

OFX accepts one bank or credit card statement at a time, including its transactions and ledger balance. Jarvis uses the nickname you supply and ignores account identifiers in the file. It keeps the original file in your control and stores only encrypted normalized records. Reimporting the same data keeps one copy. For independent records that share an amount, description, and date, include stable transaction IDs where the export provides them.

For Muse, the dashboard reads `transaction`, `account_balance`, `holding`, and `price_quote` through the DataBroker. Grant write access only to the types you want it to provide. [Muse instructions](MUSE_INTEGRATION.md) · [Source grants](MUSE_SETUP.md#connect-muse-after-reviewing-the-mock)

## Read the report

- **Overview** shows signed account balances, assets and debt, monthly cash flow, spending categories, and a six-month activity view. The account labels, as-of dates, and freshness annotations show which snapshots contributed to the report. Use the currency filter to examine each currency independently.
- **Cash flow** uses the selected posting month in the server timezone. Negative expenses reduce cash flow and positive refunds offset spending. By default, Jarvis uses signed amounts and recognizes clearly labeled transfers. For precise classifications, supply `income`, `expense`, `refund`, `transfer`, `contribution`, or `withdrawal` in the `Flow` field. Transfers and investment funding stay outside operating cash flow. A savings rate requires positive recorded income.
- **Subscription review** shows tagged subscriptions and recurring amounts that match a monthly or annual pattern. Review the dates and charges to confirm each candidate.
- **Investments** shows quantities, quote or statement values, allocation of valued holdings, and recorded net contributions. Give each brokerage account a balance snapshot to include its total value in net worth. An old quote keeps its as-of date and stale label.
- **Projection illustrations** compare the annual returns you enter. Jarvis converts each annual rate to a monthly rate, compounds it monthly, and adds your contribution at month-end. Values are nominal and model the supplied starting value, contribution, and rates. The year control lets you inspect each point. Review assumptions before using the illustration for planning.

## Set a goal or private reminder

In **Goals & reminders**, track a savings target by an amount you enter or by linking an account balance. You can set a target date and edit the goal later. Schedule a one-time, monthly, quarterly, or yearly alert for contributions, filing deadlines, account milestones, or your emergency savings review. Set the first date and number of occurrences. Recurrences follow the server timezone and use the last day for shorter months. The alerts use the existing private reminder queue and generic notification text. [Private dashboard alerts](DASHBOARD.md#reminder-alerts)

Confirm dates and eligibility with the relevant source before scheduling a reminder. [IRS filing dates](https://www.irs.gov/filing/individuals/when-to-file) · [IRS Roth IRA guidance](https://www.irs.gov/retirement-plans/roth-iras) · [CFPB emergency fund guide](https://www.consumerfinance.gov/an-essential-guide-to-building-an-emergency-fund/)

## Permissions and verification

The signed-in Money endpoints use typed request and response schemas. Reports and projections are READ. Reviewed statement imports and local goals and reminders are DRAFT. Financial payloads, goal amounts, and private reminder content are encrypted at rest. Audit entries carry operation metadata, and alarm rows carry a generic title and the scheduled time. General chat tools keep financial record contents outside the model context. [Security](../SECURITY.md)

```sh
uv run --no-sync python -m scripts.demo_money
```

The demo runs an isolated workspace with synthetic CSV and OFX imports, then repeats the workflow with mock Muse snapshots. It verifies the report totals, savings goal, projections, and reminder schedule.
