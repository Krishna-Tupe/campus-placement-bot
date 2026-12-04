"""The Telegram bot. Run it with: python bot.py"""
import json
import os
import time
from datetime import date

from dotenv import load_dotenv

load_dotenv()  # reads the .env file, must run before the imports below

import telebot
from telebot.types import InlineKeyboardButton as Button, InlineKeyboardMarkup as Keyboard

import database as db
from messages import notice_text, profile_text, rupees
from notice_reader import read_notice
from options import BRANCHES, LOCATIONS, MIN_PAY, ROLES

ADMIN_ID = int(os.environ.get("ADMIN_ID") or 0)
MAX_SHOWN = 5

bot = telebot.TeleBot(os.environ.get("BOT_TOKEN", ""), parse_mode="HTML", validate_token=False)

STUDENT_HELP = """/matches - roles that fit you
/profile - see your choices
/start - change your choices
/stop - delete your data"""

ADMIN_HELP = """

<b>Admin</b>
Send or forward a placement notice as text. I will read it and show you the details before anything is sent.
/fix - correct a detail in a draft
/stats - how many people use the bot
/demo - add demo notices
/cleardemo - remove demo notices"""


def is_admin(user_id):
    return ADMIN_ID != 0 and user_id == ADMIN_ID


# ---------- buttons ----------

def choices(kind, options, chosen=(), done=False, per_row=2):
    """Buttons for a list of options. Each button sends back its kind and position, like 'role:2'."""
    keyboard = Keyboard(row_width=per_row)
    keyboard.add(*[Button(("✅ " if o in chosen else "") + str(o), callback_data=f"{kind}:{i}") for i, o in enumerate(options)])
    if done:
        keyboard.add(Button("Done", callback_data=f"{kind}:done"))
    return keyboard


def answer_buttons(notice_id):
    return Keyboard().row(Button("Interested", callback_data=f"yes:{notice_id}"),
                          Button("Not for me", callback_data=f"no:{notice_id}"))


# ---------- asking a student the 5 questions ----------

def ask(student_id):
    """Ask whichever question comes next."""
    student = db.get_student(student_id)
    step = student["step"]
    if step == "branch":
        bot.send_message(student_id, "1 of 5: What is your branch?", reply_markup=choices("branch", BRANCHES))
    elif step == "cgpa":
        bot.send_message(student_id, "2 of 5: What is your CGPA out of 10? Type a number, like 7.25")
    elif step == "role":
        bot.send_message(student_id, "3 of 5: Which roles do you want? Choose as many as you like, then Done. Choose none for any role.",
                         reply_markup=choices("role", ROLES, student["roles"], done=True))
    elif step == "location":
        bot.send_message(student_id, "4 of 5: Where do you want to work? Choose as many as you like, then Done. Choose none for anywhere.",
                         reply_markup=choices("location", LOCATIONS, student["locations"], done=True))
    elif step == "pay":
        labels = ["Any" if p == 0 else rupees(p) for p in MIN_PAY]
        bot.send_message(student_id, "5 of 5: What is the least you would accept per month?", reply_markup=choices("pay", labels))


@bot.message_handler(commands=["start"])
def start(message):
    if message.chat.type != "private":
        return bot.reply_to(message, "Please message me directly, not in a group.")
    db.start_student(message.from_user.id, message.from_user.first_name or "Student")
    bot.send_message(message.chat.id, "Hi! I send you only the placement notices that fit you.\n\n"
                     "I save your first name, branch, CGPA and choices to do this. Send /stop any time to delete them.")
    ask(message.from_user.id)


@bot.callback_query_handler(func=lambda c: c.data.split(":")[0] in ("branch", "role", "location", "pay"))
def question_button(call):
    student_id = call.from_user.id
    kind, value = call.data.split(":")
    student = db.get_student(student_id)
    if not student or student["step"] != kind:  # an old button from an earlier question
        return bot.answer_callback_query(call.id, "That question is closed. Send /start to change your choices.")
    bot.answer_callback_query(call.id)

    if kind == "branch":
        db.update_student(student_id, "branch", BRANCHES[int(value)], "cgpa")
    elif kind == "pay":
        db.update_student(student_id, "min_pay", MIN_PAY[int(value)], "done")
    elif value == "done":
        db.set_step(student_id, "location" if kind == "role" else "pay")
    else:
        options = ROLES if kind == "role" else LOCATIONS
        db.toggle_choice(student_id, kind, options[int(value)])
        chosen = db.get_student(student_id)["roles" if kind == "role" else "locations"]
        return bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id,
                                             reply_markup=choices(kind, options, chosen, done=True))

    bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    student = db.get_student(student_id)
    if student["step"] == "done":
        bot.send_message(student_id, profile_text(student) + "\n\nAll set! I will message you when a new notice fits.")
        show_matches(student_id)
    else:
        ask(student_id)


# ---------- student commands ----------

def ready(message):
    """Returns the student if they have answered every question, otherwise asks them to."""
    student = db.get_student(message.from_user.id)
    if student and student["step"] == "done":
        return student
    if student:
        ask(student["id"])
    else:
        bot.send_message(message.chat.id, "Send /start first.")


def show_matches(student_id):
    student = db.get_student(student_id)
    ids = db.notices_for_student(student_id)
    if not ids:
        return bot.send_message(student_id, "No open notice fits you right now. I will message you when one does.")
    for notice_id in ids[:MAX_SHOWN]:
        bot.send_message(student_id, notice_text(db.get_notice(notice_id), student), reply_markup=answer_buttons(notice_id),
                         disable_web_page_preview=True)
    if len(ids) > MAX_SHOWN:
        bot.send_message(student_id, f"These {MAX_SHOWN} close first. {len(ids) - MAX_SHOWN} more fit you. "
                                     "Tap Not for me on the ones you do not want, then send /matches again.")


@bot.message_handler(commands=["matches"])
def matches(message):
    if ready(message):
        show_matches(message.from_user.id)


@bot.message_handler(commands=["profile"])
def profile(message):
    student = ready(message)
    if student:
        bot.send_message(student["id"], profile_text(student) + "\n\nSend /start to change them.")


@bot.message_handler(commands=["stop"])
def stop(message):
    db.delete_student(message.from_user.id)
    bot.send_message(message.chat.id, "Your data is deleted and I will not message you again. Send /start to come back.")


@bot.message_handler(commands=["help"])
def help_command(message):
    bot.send_message(message.chat.id, STUDENT_HELP + (ADMIN_HELP if is_admin(message.from_user.id) else ""))


@bot.message_handler(commands=["myid"])
def my_id(message):
    bot.send_message(message.chat.id, f"Your Telegram id is <code>{message.from_user.id}</code>")


@bot.callback_query_handler(func=lambda c: c.data.split(":")[0] in ("yes", "no"))
def student_answer(call):
    kind, notice_id = call.data.split(":")
    if not db.get_student(call.from_user.id) or not db.get_notice(int(notice_id)):
        return bot.answer_callback_query(call.id, "This notice is no longer available.")
    db.save_answer(call.from_user.id, int(notice_id), "interested" if kind == "yes" else "no")
    bot.answer_callback_query(call.id, "Saved. Remember to apply before the last date." if kind == "yes" else "Okay, I will not show this one again.")
    bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)


# ---------- admin: adding notices ----------

def show_draft(chat_id, notice_id):
    keyboard = Keyboard().row(Button("Send to students", callback_data=f"publish:{notice_id}"),
                              Button("Delete", callback_data=f"discard:{notice_id}"))
    bot.send_message(chat_id, f"<b>Draft {notice_id}. Check it against the notice.</b>\n\n{notice_text(db.get_notice(notice_id))}\n\n"
                     f"Role type: {db.get_notice(notice_id)['role_type'] or 'Not clear'}\n\n"
                     f"To correct something, send for example:\n<code>/fix {notice_id} deadline 2026-12-20</code>",
                     reply_markup=keyboard, disable_web_page_preview=True)


@bot.message_handler(commands=["fix"])
def fix(message):
    if not is_admin(message.from_user.id):
        return
    how = ("Use: /fix draft-number detail value\nDetails: company, role, role_type, branches, min_cgpa, stipend, ctc, locations, deadline, link\n"
           "Use commas for branches and locations. Use - to empty a detail.")
    parts = message.text.split(maxsplit=3)
    if len(parts) < 4 or not parts[1].isdigit() or parts[2] not in db.NOTICE_COLUMNS + ["branches", "locations"]:
        return bot.send_message(message.chat.id, how)
    notice_id, key, value = int(parts[1]), parts[2], parts[3].strip()
    notice = db.get_notice(notice_id)
    if not notice or notice["published"]:
        return bot.send_message(message.chat.id, "I can only change a draft that has not been sent.")
    try:
        notice[key] = check_fix(key, value)
    except ValueError as error:
        return bot.send_message(message.chat.id, str(error))
    db.update_notice(notice_id, notice)
    show_draft(message.chat.id, notice_id)


def check_fix(key, value):
    allowed = {"branches": BRANCHES, "locations": LOCATIONS, "role_type": ROLES}
    if value == "-":
        return [] if key in ("branches", "locations") else None
    if key in allowed:
        names = {o.lower(): o for o in allowed[key]}
        items = [v.strip().lower() for v in (value.split(",") if key != "role_type" else [value])]
        if any(i not in names for i in items):
            raise ValueError("Choose from: " + ", ".join(allowed[key]).replace("&", "&amp;"))
        found = list(dict.fromkeys(names[i] for i in items))
        return found[0] if key == "role_type" else found
    if key == "deadline":
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError:
            raise ValueError("Write the date like 2026-12-20")
    if key in ("min_cgpa", "stipend", "ctc"):
        try:
            number = float(value.replace(",", ""))
        except ValueError:
            raise ValueError("That needs to be a number")
        low, high = {"min_cgpa": (0, 10), "stipend": (0, 1000000), "ctc": (0, 200)}[key]
        if not low < number <= high:
            raise ValueError(f"That number should be between {low} and {high}")
        return int(number) if key == "stipend" else number
    return value


@bot.callback_query_handler(func=lambda c: c.data.split(":")[0] in ("publish", "discard"))
def draft_button(call):
    if not is_admin(call.from_user.id):
        return bot.answer_callback_query(call.id, "Only the admin can do this.")
    kind, notice_id = call.data.split(":")
    notice_id = int(notice_id)
    bot.answer_callback_query(call.id)
    bot.edit_message_reply_markup(call.message.chat.id, call.message.message_id, reply_markup=None)
    if kind == "discard":
        db.delete_draft(notice_id)
        return bot.send_message(call.message.chat.id, f"Draft {notice_id} deleted.")
    if not db.publish_notice(notice_id):
        return bot.send_message(call.message.chat.id, "This was already sent or deleted.")
    sent, failed = send_to_students(notice_id)
    bot.send_message(call.message.chat.id, f"Sent to {sent} matching students." + (f" {failed} could not be reached." if failed else ""))


def send_to_students(notice_id):
    notice, sent, failed = db.get_notice(notice_id), 0, 0
    for student_id in db.students_for_notice(notice_id):
        try:
            bot.send_message(student_id, "New notice for you\n\n" + notice_text(notice, db.get_student(student_id)),
                             reply_markup=answer_buttons(notice_id), disable_web_page_preview=True)
            sent += 1
        except telebot.apihelper.ApiTelegramException:  # for example, the student blocked the bot
            failed += 1
        time.sleep(0.05)  # stay under Telegram's limit of about 30 messages a second
    return sent, failed


@bot.message_handler(commands=["stats"])
def stats(message):
    if is_admin(message.from_user.id):
        bot.send_message(message.chat.id, "\n".join(f"{k.capitalize()}: {v}" for k, v in db.stats().items()))


@bot.message_handler(commands=["demo"])
def demo(message):
    if not is_admin(message.from_user.id):
        return
    db.delete_demo_notices()
    with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "demo_notices.json"), encoding="utf-8") as file:
        items = json.load(file)
    for item in items:
        db.add_notice(item["answer"], published=True, demo=True)
    bot.send_message(message.chat.id, f"Added {len(items)} demo notices. They are marked as demo. Try /matches")


@bot.message_handler(commands=["cleardemo"])
def clear_demo(message):
    if is_admin(message.from_user.id):
        bot.send_message(message.chat.id, f"Removed {db.delete_demo_notices()} demo notices.")


# ---------- any other text: a CGPA, or a notice from the admin ----------

@bot.message_handler(content_types=["text"], chat_types=["private"])
def other_text(message):
    student = db.get_student(message.from_user.id)
    if student and student["step"] == "cgpa" and len(message.text) < 10:
        try:
            cgpa = float(message.text.strip().replace(",", "."))
        except ValueError:
            cgpa = 0
        if not 1 <= cgpa <= 10:
            return bot.send_message(message.chat.id, "Please type your CGPA as a number from 1 to 10, like 7.25")
        db.update_student(student["id"], "cgpa", cgpa, "role")
        return ask(student["id"])

    if is_admin(message.from_user.id) and len(message.text) >= 40:
        bot.send_message(message.chat.id, "Reading the notice. This can take up to a minute.")
        try:
            notice = read_notice(message.text)
        except Exception as error:  # the AI is off, slow or gave a bad answer
            print("Could not read notice:", repr(error))
            return bot.send_message(message.chat.id, "I could not read it. Check that Ollama is running, then send the notice again.")
        return show_draft(message.chat.id, db.add_notice(notice))

    bot.send_message(message.chat.id, "I did not understand that. Here is what I can do:\n\n" + STUDENT_HELP)


if __name__ == "__main__":
    if not os.environ.get("BOT_TOKEN"):
        raise SystemExit("Put your bot token in the .env file first. The README shows how.")
    db.create_tables()
    try:
        username = bot.get_me().username
    except telebot.apihelper.ApiTelegramException:
        raise SystemExit("Telegram did not accept the token. Copy it again from BotFather into .env, with no spaces.")
    print(f"Bot is running as @{username}. Press Ctrl+C to stop.")
    if not ADMIN_ID:
        print("No admin yet. Send /myid to the bot, then put that number in .env as ADMIN_ID and restart.")
    bot.infinity_polling(skip_pending=False)
