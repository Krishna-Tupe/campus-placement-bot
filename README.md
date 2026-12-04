# Campus Placement Bot

A Telegram bot that sends each student only the placement notices that fit them.

College placement notices arrive as long messages in busy groups, and most do not apply to most students. This bot reads each notice with an LLM, matches it with every student's branch, CGPA, roles, locations and minimum pay using SQL, and tells the student why it fits and when it closes.

## How it works

1. A student sends `/start` and answers 5 questions, mostly with buttons.
2. The admin sends a placement notice to the bot as normal text.
3. An LLM picks out the company, role, pay, eligibility, location, last date and link.
4. The code checks the LLM's answer against the notice. A number, date, city or link that is not really in the notice is removed.
5. The admin checks the draft, corrects it if needed, and taps **Send to students**.
6. One SQL query finds the students who fit. Each gets the notice with the reason it matches and the last date.
7. Students tap **Interested** or **Not for me**. Notices they say no to are not shown again.

## Screenshots

These use made-up demo notices.

**A student gets a notice that fits, with the reason**

<img src="student.png" alt="A student's choices and a matching notice with the reason it was sent" width="520">

**The admin pastes a notice and checks the draft**

<img src="admin.png" alt="A pasted notice and the draft the LLM made from it" width="620">

## Design choices

- **The LLM only reads. SQL decides.** Eligibility is a yes or no rule, so it is checked in the database and not by the LLM.
- **Missing details stay empty.** If a notice does not mention CGPA, the bot does not guess one. It skips that check and tells the student to confirm it.
- **A person checks before anything is sent.** LLMs make mistakes, and a wrong last date could cost a student a job.
- **Little data is kept.** The bot stores a first name, Telegram id, branch, CGPA, choices and answers. `/stop` deletes all of it.

## Files

| File | What it does |
|---|---|
| `bot.py` | Telegram commands, buttons and admin tools |
| `notice_reader.py` | Sends a notice to the LLM and checks the answer |
| `database.py` | SQLite tables and the matching query |
| `messages.py` | Writes the messages students see |
| `options.py` | Branches, roles, cities and pay choices |
| `test_bot.py` | Automatic tests |
| `check_reader.py` | Measures how well the LLM reads the demo notices |
| `demo_notices.json` | 15 made-up notices with the correct answers |

## Run it

You need Python 3.10 or newer and [Ollama](https://ollama.com) with the Llama 3.1 model.

```bash
ollama pull llama3.1
python3 -m venv venv
venv/bin/pip install -r requirements.txt
cp env.example .env
```

1. On Telegram, message `@BotFather`, send `/newbot` and follow the steps. Put the token it gives you in `.env` as `BOT_TOKEN`.
2. Start the bot: `venv/bin/python bot.py`
3. Send `/myid` to your bot. Put that number in `.env` as `ADMIN_ID`, then stop the bot with Ctrl+C and start it again.
4. Send `/demo` to add the demo notices, then `/start` to try it as a student.

The bot answers only while this program is running and the computer is awake. On a Mac, `caffeinate -i venv/bin/python bot.py` stops it from sleeping.

To use an online LLM instead of Ollama, set `LLM_URL`, `LLM_MODEL` and `LLM_API_KEY` in `.env`. Any service with an OpenAI-style chat endpoint should work.

## Tests

```bash
venv/bin/pip install pytest
venv/bin/python -m pytest
venv/bin/python check_reader.py
```

On the 15 demo notices, Llama 3.1 (8B) with the code checks got 149 of 150 details right. These notices are made up, and some checks were improved after seeing mistakes on them, so expect a lower score on real notices. That is why the admin checks every draft.

## Limits

- It reads text only, not photos or PDFs of notices.
- It checks branch and CGPA, but not backlogs, 10th and 12th marks or passing year.
- Students still need to read the original notice before applying.
