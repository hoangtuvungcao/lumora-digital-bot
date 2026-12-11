# Lumora Digital Bot

Turn a **[Lumora](https://getlumora.pages.dev/)** conversation into a shop for games, AI consulting and digital services.

[Download Lumora](https://getlumora.pages.dev/download/) · [Lumora bot documentation](https://getlumora.pages.dev/developers/) · [Tiếng Việt](README.md)

Customers browse products, build a cart, place orders and receive digital goods in chat. Shop owners manage prices, stock, payment reviews and support with bot commands. Built with the official Lumora Python SDK and SQLite; the bot runs on your computer without a separate storefront website.

The bot interface is currently in Vietnamese. Product names and descriptions are configurable.

## What is included

- Product categories for games, AI and other digital services.
- Inline buttons, carts, coupons and order history.
- Stock reservations, order expiration and protection against duplicate checkout.
- Admin permissions, configurable bank details and unique payment references.
- Automatic code allocation after approval and manual service delivery.
- Support tickets, refund records and durable notification retries.
- A local terminal demo and a Linux launcher that stops the bot when its IDE exits.

**Payments require manual bank verification by the shop owner.** A customer's “payment sent” button does not approve payment. The bot does not perform bank transfers or automatic refunds.

## Try the demo

Requirements: Python 3.11+, Git and Internet access to install the SDK.

```bash
git clone https://github.com/hoangtuvungcao/lumora-digital-bot.git
cd lumora-digital-bot
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python demo.py
```

On Windows, use `py -m venv .venv` and `.venv\Scripts\python.exe`.

Enter `/start` or `/buy steam100 1`, then enter a displayed number to press a button. `:admin` and `:buyer` switch roles; `:quit` exits. The demo needs no Lumora account, token or runner. It uses temporary data and simulated goods; nothing is sold or paid for.

## Connect to Lumora

1. **[Download Lumora](https://getlumora.pages.dev/download/)** and open **Bot Studio / Xưởng Bot**. Send `/newbot`, choose a name and a username ending in `bot`.
2. Install the official runner, then create your local settings file:

   ```bash
   .venv/bin/python scripts/install_runner.py
   cp .env.example .env
   chmod 600 .env
   ```

   Windows: copy the file with `Copy-Item .env.example .env` in PowerShell, skip `chmod` and set `LUMORAD=.tools/lumora-bot-runner.exe`.
3. Put your Bot Studio token in `LUMORA_BOT_TOKEN` inside `.env`. Start setup mode:

   ```bash
   .venv/bin/python bot.py --bootstrap
   ```

4. Find your bot in Lumora and send `/whoami` from your own account. Copy the returned **52-character peer ID** into `SHOP_ADMINS`; separate multiple admin IDs with commas. Stop the setup process with Ctrl+C.
5. Check the connection settings and run:

   ```bash
   .venv/bin/python bot.py --check
   .venv/bin/python bot.py
   ```

`--check` validates configuration, not your credentials against the network or bank. Keep one running process per token. The bot must remain running to respond; Ctrl+C stops it.

On Linux, run `.venv/bin/python run_terminal.py` inside VS Code / Antigravity if you want the bot to shut down when the IDE closes. Automatic IDE lifecycle detection is not tested on macOS or Windows.

## Configure your shop

From your admin account, send `/start`, then `/admin`. For bank details, send one message in this format, replacing the fields with your own information:

```text
/bank Bank name|Account number|Account holder
```

Checkout stays blocked until complete bank details are available. `/bank` without arguments shows the current configuration. Existing orders retain the bank information saved when they were created.

Products are initially hidden and there are **no demo codes in production stock**. Set your own prices and descriptions, import real codes if relevant, then enable each product:

```text
/product ai-consult|ai|AI consulting, 60 minutes|199000|manual|Agree on a time with support before payment.
/enable ai-consult 1
```

Categories: `game`, `ai`, `other`. Fulfillment: `auto` allocates a stock code after payment approval; `manual` requires shop delivery. Prices are integer VND amounts. For automatic products, `/stock SKU` followed by a newline and one code per line imports stock.

Customers use `/shop`, `/cart`, `/orders` and `/support`. Admins verify bank statements before `/approve ORDER_ID BANK_TRANSACTION_ID`; use `/fulfill ORDER_ID delivery text` for manual services. `/refund` and `/refunded` record an externally performed refund; they do not move money.

The [full Vietnamese guide](docs/HUONG_DAN.md) covers coupons, stock, cancellations, support, backups and token rotation.

## Tests and contributions

```bash
.venv/bin/python -m unittest discover -v
# With the official native runner on Linux x86_64:
RUN_REAL_RUNNER=1 .venv/bin/python -m unittest discover -v
```

There are 65 tests covering shop logic, SDK integration, configuration, native runner behavior and terminal lifecycle. Tests use temporary data. Native tests send only to the test bot's own saved messages. See the [test report](TEST_REPORT.md) for scope and limitations; passing tests are not a guarantee of all production outcomes.

[Contributions](CONTRIBUTING.md) are welcome. Do not include tokens, customer data, real stock or payment information in issues or pull requests.

This bot's source code is licensed under [MIT](LICENSE). Lumora, its SDK and runner are distributed separately under their respective licenses and terms.

**Build more with Lumora:** [Website](https://getlumora.pages.dev/) · [Download](https://getlumora.pages.dev/download/) · [Developer docs](https://getlumora.pages.dev/developers/) · [Releases](https://github.com/hoangtuvungcao/get_lumora/releases)
