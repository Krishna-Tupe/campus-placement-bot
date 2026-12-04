"""Turns students and notices into the text people read on Telegram."""
from datetime import date
from html import escape


def rupees(amount):
    """75000 -> Rs 75,000 and 125000 -> Rs 1,25,000"""
    digits = str(int(amount))
    head, tail = digits[:-3], digits[-3:]
    while len(head) > 2:
        tail = head[-2:] + "," + tail
        head = head[:-2]
    return "Rs " + (head + "," + tail if head else tail)


def pay_text(notice):
    parts = []
    if notice["stipend"]:
        parts.append(f"{rupees(notice['stipend'])} per month")
    if notice["ctc"]:
        parts.append(f"{notice['ctc']:g} LPA")
    return ", ".join(parts) or "Not mentioned"


def deadline_text(deadline, today=None):
    if not deadline:
        return "Not mentioned"
    day = date.fromisoformat(deadline)
    left = (day - (today or date.today())).days
    note = {0: " (today)", 1: " (tomorrow)"}.get(left, f" ({left} days left)" if left > 1 else " (closed)")
    return f"{day.day} {day:%B %Y}{note}"


def reasons(student, notice):
    """Why this role was sent to this student."""
    result = []
    if notice["branches"]:
        result.append(f"{student['branch']} students can apply")
    if notice["min_cgpa"]:
        result.append(f"your CGPA {student['cgpa']:g} meets the {notice['min_cgpa']:g} cutoff")
    if notice["role_type"] and notice["role_type"] in student["roles"]:
        result.append(f"you chose {notice['role_type']} roles")
    places = [l for l in notice["locations"] if l in student["locations"]]
    if places:
        result.append(f"you chose {' and '.join(places)}")
    if student["min_pay"] and (notice["stipend"] or notice["ctc"]):
        result.append(f"it pays at least {rupees(student['min_pay'])} per month")
    return result or ["it has no rule that stops you from applying"]


def notice_text(notice, student=None, today=None):
    e = lambda value: escape(str(value)) if value else "Not mentioned"
    lines = []
    if notice["demo"]:
        lines.append("DEMO NOTICE, not a real job")
    lines += [
        f"<b>{e(notice['company'])}</b>",
        e(notice["role"]),
        "",
        f"Pay: {pay_text(notice)}",
        f"Location: {e(', '.join(notice['locations']))}",
        f"Branches: {e(', '.join(notice['branches']) or 'All, or not mentioned')}",
        f"Minimum CGPA: {e(notice['min_cgpa'])}",
        f"Last date: <b>{deadline_text(notice['deadline'], today)}</b>",
    ]
    if notice["link"]:
        lines.append(f"Apply: {e(notice['link'])}")
    if student:
        lines += ["", "Why you got this: " + escape("; ".join(reasons(student, notice))) + "."]
        missing = [name for name, key in (("CGPA", "min_cgpa"), ("pay", "stipend")) if not notice[key] and not (key == "stipend" and notice["ctc"])]
        if missing:
            lines.append(f"The notice does not mention {' or '.join(missing)}, so check before you apply.")
    return "\n".join(lines)


def profile_text(student):
    return "\n".join([
        "<b>Your choices</b>",
        f"Branch: {escape(student['branch'] or '')}",
        f"CGPA: {student['cgpa']:g}",
        f"Roles: {escape(', '.join(student['roles']) or 'Any')}",
        f"Locations: {escape(', '.join(student['locations']) or 'Any')}",
        f"Minimum pay: {rupees(student['min_pay']) + ' per month' if student['min_pay'] else 'Any'}",
    ])
