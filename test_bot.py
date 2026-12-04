"""Run with: pytest. These tests do not need Telegram or the LLM."""
from datetime import date, timedelta
from types import SimpleNamespace

import pytest

import bot as app
import database as db
from messages import notice_text, rupees
from notice_reader import clean
from options import BRANCHES, LOCATIONS, MIN_PAY, ROLES

TODAY = date(2026, 12, 4)
SOON = (date.today() + timedelta(days=5)).isoformat()
ADMIN, STUDENT = 1, 2


@pytest.fixture(autouse=True)
def empty_database(tmp_path, monkeypatch):
    monkeypatch.setattr(db, "DB_FILE", str(tmp_path / "test.db"))
    db.create_tables()


def add_student(student_id=STUDENT, branch="E&TC", cgpa=7.25, roles=("Software",), locations=("Pune",), min_pay=25000):
    db.start_student(student_id, "Asha")
    db.update_student(student_id, "branch", branch, "cgpa")
    db.update_student(student_id, "cgpa", cgpa, "role")
    for r in roles:
        db.toggle_choice(student_id, "role", r)
    for l in locations:
        db.toggle_choice(student_id, "location", l)
    db.update_student(student_id, "min_pay", min_pay, "done")


def make(**changes):
    notice = dict(company="Acme", role="Engineer", role_type="Software", branches=["E&TC", "IT"], min_cgpa=7.0,
                  stipend=30000, ctc=None, locations=["Pune"], deadline=SOON, link=None)
    return {**notice, **changes}


# ---------- matching ----------

@pytest.mark.parametrize("changes, fits", [
    ({}, True),
    ({"branches": ["Civil"]}, False),
    ({"branches": []}, True),
    ({"min_cgpa": 7.25}, True),
    ({"min_cgpa": 7.5}, False),
    ({"min_cgpa": None}, True),
    ({"stipend": 20000}, False),
    ({"stipend": None, "ctc": 3.0}, True),       # 3 LPA is exactly 25,000 a month
    ({"stipend": None, "ctc": 2.9}, False),
    ({"stipend": None, "ctc": None}, True),
    ({"role_type": "Data"}, False),
    ({"role_type": None}, True),
    ({"locations": ["Mumbai"]}, False),
    ({"locations": ["Mumbai", "Pune"]}, True),
    ({"locations": []}, True),
    ({"deadline": date.today().isoformat()}, True),
    ({"deadline": (date.today() - timedelta(days=1)).isoformat()}, False),
    ({"deadline": None}, True),
])
def test_matching(changes, fits):
    add_student()
    notice_id = db.add_notice(make(**changes), published=True)
    assert db.notices_for_student(STUDENT) == ([notice_id] if fits else [])
    assert db.students_for_notice(notice_id) == ([STUDENT] if fits else [])


def test_no_choices_means_any():
    add_student(roles=(), locations=(), min_pay=0)
    db.add_notice(make(role_type="Data", locations=["Chennai"], stipend=5000), published=True)
    assert len(db.notices_for_student(STUDENT)) == 1


def test_drafts_and_unfinished_students_never_match():
    add_student()
    draft = db.add_notice(make())
    assert db.notices_for_student(STUDENT) == []
    db.publish_notice(draft)
    db.set_step(STUDENT, "pay")
    assert db.students_for_notice(draft) == []


# ---------- checking the LLM's answer ----------

def test_invented_details_are_removed():
    text = "Acme is hiring engineers in Pune. Apply by 14 December 2026."
    raw = {"company": "Acme", "role": "Engineer", "role_type": "Wizard", "branches": ["IT", "Magic"], "min_cgpa": 7.5, "stipend": "lots",
           "ctc": 12, "cities": ["Pune", "Mumbai"], "deadline": "2026-12-25", "link": "https://fake.example.com"}
    got = clean(raw, text, TODAY)
    assert got == {"company": "Acme", "role": "Engineer", "role_type": None, "branches": [], "min_cgpa": None, "stipend": None,
                   "ctc": None, "locations": ["Pune"], "deadline": None, "link": None}


def test_correct_details_are_kept():
    text = "Acme, Gurgaon. 75k per month, PPO 25 LPA. CGPA 7+. Last date 5/12/2026. https://example.com/a"
    got = clean({"stipend": 75000, "ctc": 25, "min_cgpa": 7, "cities": ["Gurgaon"], "deadline": "2026-12-05", "link": "https://example.com/a"}, text, TODAY)
    assert (got["stipend"], got["ctc"], got["min_cgpa"], got["locations"], got["deadline"], got["link"]) == (
        75000, 25, 7, ["Delhi NCR"], "2026-12-05", "https://example.com/a")


def test_indian_dates_are_day_first():
    for llm_answer in ("2026-10-12", "2026-12-10"):
        assert clean({"deadline": llm_answer}, "Register before 10/12/2026", TODAY)["deadline"] == "2026-12-10"


@pytest.mark.parametrize("text, stipend, ctc", [
    ("Stipend 60,000 pm. Apply before 5 PM", 60000, None),
    ("40k per month + PPO of 12 LPA", 40000, 12),
    ("Rs. 25,000/month", 25000, None),
    ("Rs 35,000/- per month, 6.5 LPA later", 35000, 6.5),
    ("CTC 5 to 7 LPA", None, None),
    ("6 LPA for testers, 9 LPA for developers", None, None),
    ("Duration 6 months, 120 openings", None, None),
])
def test_pay_backup(text, stipend, ctc):
    got = clean({"stipend": 999999, "ctc": 1200}, text, TODAY)
    assert (got["stipend"], got["ctc"]) == (stipend, ctc)


def test_invented_branch_is_removed():
    assert clean({"branches": ["Computer", "IT"]}, "Software roles. Apply for it soon.", TODAY)["branches"] == []
    assert clean({"branches": ["Computer", "E&TC"]}, "For CSE and ENTC students", TODAY)["branches"] == ["Computer", "E&TC"]


def test_broken_answers_do_not_crash():
    assert clean({"branches": "IT", "cities": None, "min_cgpa": [], "deadline": 5, "role_type": ["Data"]}, "x", TODAY)["branches"] == []


# ---------- the whole conversation, with a pretend Telegram ----------

@pytest.fixture
def chat(monkeypatch):
    """Records what the bot says. say() types a message, tap() presses a button."""
    sent, popups = [], []
    monkeypatch.setattr(app, "ADMIN_ID", ADMIN)
    monkeypatch.setattr(app.bot, "threaded", False)
    monkeypatch.setattr(app.bot, "send_message", lambda chat_id, text, **kw: sent.append((chat_id, text, kw.get("reply_markup"))))
    monkeypatch.setattr(app.bot, "answer_callback_query", lambda call_id, text=None, **kw: popups.append(text))
    monkeypatch.setattr(app.bot, "edit_message_reply_markup", lambda *a, **kw: None)

    def user(user_id):
        return {"id": user_id, "is_bot": False, "first_name": "Asha"}

    def message(user_id, text):
        entities = [{"type": "bot_command", "offset": 0, "length": len(text.split()[0])}] if text.startswith("/") else []
        return {"message_id": 1, "date": 0, "chat": {"id": user_id, "type": "private"}, "from": user(user_id), "text": text, "entities": entities}

    def say(user_id, text):
        sent.clear()
        app.bot.process_new_messages([app.telebot.types.Message.de_json(message(user_id, text))])
        return "\n".join(t for _, t, _ in sent)

    def tap(user_id, data):
        sent.clear()
        popups.clear()
        call = {"id": "1", "from": user(user_id), "message": message(user_id, "x"), "chat_instance": "1", "data": data}
        app.bot.process_new_callback_query([app.telebot.types.CallbackQuery.de_json(call)])
        return "\n".join(t for _, t, _ in sent)

    return SimpleNamespace(say=say, tap=tap, sent=sent, popups=popups)


def join(chat, user_id=STUDENT):
    chat.say(user_id, "/start")
    chat.tap(user_id, f"branch:{BRANCHES.index('E&TC')}")
    chat.say(user_id, "7.25")
    chat.tap(user_id, f"role:{ROLES.index('Software')}")
    chat.tap(user_id, "role:done")
    chat.tap(user_id, f"location:{LOCATIONS.index('Pune')}")
    chat.tap(user_id, "location:done")
    return chat.tap(user_id, f"pay:{MIN_PAY.index(25000)}")


def test_student_joins_and_gets_a_match(chat):
    db.add_notice(make(), published=True)
    text = join(chat)
    assert "All set!" in text and "Acme" in text and "Why you got this" in text and "you chose Pune" in text


def test_wrong_cgpa_is_asked_again(chat):
    chat.say(STUDENT, "/start")
    chat.tap(STUDENT, "branch:0")
    for bad in ("hello", "72", "0", "nan"):
        assert "number from 1 to 10" in chat.say(STUDENT, bad)
    assert "3 of 5" in chat.say(STUDENT, "8,1")


def test_old_buttons_do_nothing(chat):
    join(chat)
    chat.tap(STUDENT, "branch:0")
    assert db.get_student(STUDENT)["branch"] == "E&TC"
    assert "closed" in chat.popups[0]


def test_not_for_me_hides_the_notice(chat):
    notice_id = db.add_notice(make(), published=True)
    join(chat)
    chat.tap(STUDENT, f"no:{notice_id}")
    assert "No open notice" in chat.say(STUDENT, "/matches")


def test_stop_deletes_everything(chat):
    notice_id = db.add_notice(make(), published=True)
    join(chat)
    chat.tap(STUDENT, f"yes:{notice_id}")
    assert db.stats()["interested"] == 1
    chat.say(STUDENT, "/stop")
    assert db.get_student(STUDENT) is None and db.stats()["interested"] == 0
    assert "Send /start first" in chat.say(STUDENT, "/matches")


def test_admin_adds_fixes_and_sends_a_notice(chat, monkeypatch):
    join(chat)
    monkeypatch.setattr(app, "read_notice", lambda text: make(branches=["Civil"]))
    assert "Draft 1" in chat.say(ADMIN, "Acme is hiring engineers, please read this long notice")
    assert "Choose from" in chat.say(ADMIN, "/fix 1 branches Magic")
    assert "E&amp;TC" in chat.say(ADMIN, "/fix 1 branches e&tc, it")
    chat.tap(ADMIN, "publish:1")
    assert [s[0] for s in chat.sent] == [STUDENT, ADMIN] and "Sent to 1 matching" in chat.sent[1][1]
    assert "already sent" in chat.tap(ADMIN, "publish:1")


def test_students_cannot_use_admin_tools(chat, monkeypatch):
    monkeypatch.setattr(app, "read_notice", lambda text: pytest.fail("a student reached the notice reader"))
    db.add_notice(make())
    for text in ("/demo", "/stats", "/cleardemo", "/fix 1 company Hacked", "A long message that looks like a placement notice to the bot"):
        chat.say(STUDENT, text)
    chat.tap(STUDENT, "publish:1")
    assert db.get_notice(1)["published"] == 0 and db.get_notice(1)["company"] == "Acme" and db.stats()["demo notices"] == 0


def test_reader_problem_is_explained(chat, monkeypatch):
    def broken(text):
        raise ConnectionError
    monkeypatch.setattr(app, "read_notice", broken)
    assert "could not read it" in chat.say(ADMIN, "Acme is hiring engineers, please read this long notice")


def test_demo_notices_are_marked(chat):
    chat.say(ADMIN, "/demo")
    assert "DEMO NOTICE" in notice_text(db.get_notice(1))
    assert "Removed 15" in chat.say(ADMIN, "/cleardemo")


def test_text_is_safe_and_readable():
    text = notice_text({**make(company="<b>A&B"), "demo": 0})
    assert "&lt;b&gt;A&amp;B" in text
    assert rupees(125000) == "Rs 1,25,000" and rupees(900) == "Rs 900"
