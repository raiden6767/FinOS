# FinOS

FinOS is a beginner-friendly paper-trading and financial education app. Each account opens with **$10,000 in virtual USD**. Follow a lesson, search real stocks, ETFs, and cryptocurrencies by name or symbol, preview a market order, and track your simulated holdings.

## Run locally

Use Python 3.10 or newer. From the repository directory on Windows (PowerShell):

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m flask --app finos run
```

On macOS or Linux:

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m flask --app finos run
```

Open http://127.0.0.1:5000 and create an account. SQLite creates `instance/finos.sqlite3` on startup. The database stores users, balances, holdings, fills, lesson progress, and market stages. A fresh installation starts with an empty database.

## Practice flow

1. Register and open the first lesson.
2. Find AAPL in **Markets**. Preview one share, then place the practice order.
3. Check **Portfolio** to see your remaining cash and the fill.
4. Advance from Opening to Rally, Pullback, and Recovery. In Recovery, review how your portfolio changed, how many trades you filled, and how much of your portfolio is in its largest holding. You can keep practicing at Recovery prices.
5. Return to **Learn** and check your understanding. FinOS saves completed quizzes.

Every quote is synthetic. The sample prices move through a fixed offline scenario and round to $10 increments so fractional trades are exact to the cent. Orders support 0.001-unit increments and fill immediately at the displayed quote. The app uses real instrument identifiers for recognition, with virtual funds and no connections to live feeds or brokers. This release covers immediate buy and sell orders and guided basics. Advanced order types, leverage, derivatives, and AI mentoring are outside this release. A future optional mentoring integration belongs on the backend and would run only for the final session review.

## Tests

Run with the virtual environment’s Python:

```sh
python -m unittest discover -s tests -v
```

## Configuration

The development server is for local use. Set a long random `FINOS_SECRET_KEY` in the environment to keep sessions valid across restarts. By default, each process uses a random key. Configure `FINOS_HTTPS=1` when serving over HTTPS to mark the session cookie Secure. Public deployment would also require a production WSGI server and rate limiting for authentication.
