"""Stores students and notices in SQLite, and finds which ones match using SQL."""
import os
import sqlite3
from contextlib import contextmanager
from datetime import date

DB_FILE = os.environ.get("DB_FILE", "placement.db")

TABLES = """
CREATE TABLE IF NOT EXISTS students (
    id       INTEGER PRIMARY KEY,      -- Telegram user id
    name     TEXT NOT NULL,
    branch   TEXT,
    cgpa     REAL,
    min_pay  INTEGER NOT NULL DEFAULT 0,
    step     TEXT NOT NULL DEFAULT 'branch'   -- which question comes next; 'done' when finished
);
CREATE TABLE IF NOT EXISTS student_roles (
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    role       TEXT NOT NULL,
    PRIMARY KEY (student_id, role)
);
CREATE TABLE IF NOT EXISTS student_locations (
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    location   TEXT NOT NULL,
    PRIMARY KEY (student_id, location)
);
CREATE TABLE IF NOT EXISTS notices (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    company   TEXT,
    role      TEXT,
    role_type TEXT,
    min_cgpa  REAL,
    stipend   INTEGER,                 -- rupees per month
    ctc       REAL,                    -- lakh rupees per year
    deadline  TEXT,                    -- YYYY-MM-DD
    link      TEXT,
    published INTEGER NOT NULL DEFAULT 0,
    demo      INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS notice_branches (
    notice_id INTEGER NOT NULL REFERENCES notices(id) ON DELETE CASCADE,
    branch    TEXT NOT NULL,
    PRIMARY KEY (notice_id, branch)
);
CREATE TABLE IF NOT EXISTS notice_locations (
    notice_id INTEGER NOT NULL REFERENCES notices(id) ON DELETE CASCADE,
    location  TEXT NOT NULL,
    PRIMARY KEY (notice_id, location)
);
CREATE TABLE IF NOT EXISTS answers (
    student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE,
    notice_id  INTEGER NOT NULL REFERENCES notices(id) ON DELETE CASCADE,
    answer     TEXT NOT NULL,          -- 'interested' or 'no'
    PRIMARY KEY (student_id, notice_id)
);
"""

# One query does all the matching. If a notice does not mention something (NULL, or no rows),
# that check is skipped, so a student never misses a role because of a missing detail.
MATCH = """
SELECT s.id AS student_id, n.id AS notice_id
FROM students s
JOIN notices n ON n.published = 1
WHERE s.step = 'done'
  AND (n.deadline IS NULL OR n.deadline >= :today)
  AND (n.min_cgpa IS NULL OR s.cgpa >= n.min_cgpa)
  AND (COALESCE(n.stipend, n.ctc * 100000 / 12) IS NULL
       OR COALESCE(n.stipend, n.ctc * 100000 / 12) >= s.min_pay)
  AND (NOT EXISTS (SELECT 1 FROM notice_branches b WHERE b.notice_id = n.id)
       OR EXISTS (SELECT 1 FROM notice_branches b WHERE b.notice_id = n.id AND b.branch = s.branch))
  AND (n.role_type IS NULL
       OR NOT EXISTS (SELECT 1 FROM student_roles r WHERE r.student_id = s.id)
       OR EXISTS (SELECT 1 FROM student_roles r WHERE r.student_id = s.id AND r.role = n.role_type))
  AND (NOT EXISTS (SELECT 1 FROM notice_locations l WHERE l.notice_id = n.id)
       OR NOT EXISTS (SELECT 1 FROM student_locations p WHERE p.student_id = s.id)
       OR EXISTS (SELECT 1 FROM notice_locations l
                  JOIN student_locations p ON p.location = l.location
                  WHERE l.notice_id = n.id AND p.student_id = s.id))
"""


@contextmanager
def connect():
    conn = sqlite3.connect(DB_FILE)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        with conn:  # saves on success, undoes everything if there is an error
            yield conn
    finally:
        conn.close()


def create_tables():
    with connect() as db:
        db.executescript(TABLES)


# ---------- students ----------

def start_student(student_id, name):
    """Add a student, or clear an existing student's choices so they can answer again."""
    with connect() as db:
        db.execute("""INSERT INTO students (id, name) VALUES (?, ?)
                      ON CONFLICT(id) DO UPDATE SET name = excluded.name, step = 'branch'""", (student_id, name))
        db.execute("DELETE FROM student_roles WHERE student_id = ?", (student_id,))
        db.execute("DELETE FROM student_locations WHERE student_id = ?", (student_id,))


def update_student(student_id, column, value, next_step):
    if column not in ("branch", "cgpa", "min_pay"):
        raise ValueError(column)
    with connect() as db:
        db.execute(f"UPDATE students SET {column} = ?, step = ? WHERE id = ?", (value, next_step, student_id))


def set_step(student_id, step):
    with connect() as db:
        db.execute("UPDATE students SET step = ? WHERE id = ?", (step, student_id))


def toggle_choice(student_id, kind, value):
    """Add a role or location if it is not chosen, remove it if it is."""
    table, column = {"role": ("student_roles", "role"), "location": ("student_locations", "location")}[kind]
    with connect() as db:
        removed = db.execute(f"DELETE FROM {table} WHERE student_id = ? AND {column} = ?", (student_id, value)).rowcount
        if not removed:
            db.execute(f"INSERT INTO {table} VALUES (?, ?)", (student_id, value))


def get_student(student_id):
    with connect() as db:
        row = db.execute("SELECT * FROM students WHERE id = ?", (student_id,)).fetchone()
        if not row:
            return None
        student = dict(row)
        student["roles"] = [r[0] for r in db.execute("SELECT role FROM student_roles WHERE student_id = ?", (student_id,))]
        student["locations"] = [r[0] for r in db.execute("SELECT location FROM student_locations WHERE student_id = ?", (student_id,))]
        return student


def delete_student(student_id):
    with connect() as db:
        db.execute("DELETE FROM students WHERE id = ?", (student_id,))


# ---------- notices ----------

NOTICE_COLUMNS = ["company", "role", "role_type", "min_cgpa", "stipend", "ctc", "deadline", "link"]


def add_notice(notice, published=False, demo=False):
    with connect() as db:
        values = [notice.get(c) for c in NOTICE_COLUMNS] + [int(published), int(demo)]
        notice_id = db.execute(f"INSERT INTO notices ({', '.join(NOTICE_COLUMNS)}, published, demo) "
                               f"VALUES ({', '.join('?' * len(values))})", values).lastrowid
        _save_lists(db, notice_id, notice)
        return notice_id


def update_notice(notice_id, notice):
    with connect() as db:
        db.execute(f"UPDATE notices SET {', '.join(c + ' = ?' for c in NOTICE_COLUMNS)} WHERE id = ?",
                   [notice.get(c) for c in NOTICE_COLUMNS] + [notice_id])
        db.execute("DELETE FROM notice_branches WHERE notice_id = ?", (notice_id,))
        db.execute("DELETE FROM notice_locations WHERE notice_id = ?", (notice_id,))
        _save_lists(db, notice_id, notice)


def _save_lists(db, notice_id, notice):
    db.executemany("INSERT INTO notice_branches VALUES (?, ?)", [(notice_id, b) for b in notice.get("branches", [])])
    db.executemany("INSERT INTO notice_locations VALUES (?, ?)", [(notice_id, l) for l in notice.get("locations", [])])


def get_notice(notice_id):
    with connect() as db:
        row = db.execute("SELECT * FROM notices WHERE id = ?", (notice_id,)).fetchone()
        if not row:
            return None
        notice = dict(row)
        notice["branches"] = [r[0] for r in db.execute("SELECT branch FROM notice_branches WHERE notice_id = ?", (notice_id,))]
        notice["locations"] = [r[0] for r in db.execute("SELECT location FROM notice_locations WHERE notice_id = ?", (notice_id,))]
        return notice


def publish_notice(notice_id):
    """Returns False if it was already published, so a double tap cannot send it twice."""
    with connect() as db:
        return db.execute("UPDATE notices SET published = 1 WHERE id = ? AND published = 0", (notice_id,)).rowcount == 1


def delete_draft(notice_id):
    with connect() as db:
        db.execute("DELETE FROM notices WHERE id = ? AND published = 0", (notice_id,))


def delete_demo_notices():
    with connect() as db:
        return db.execute("DELETE FROM notices WHERE demo = 1").rowcount


# ---------- matching and answers ----------

def notices_for_student(student_id, today=None):
    """Matching notices, soonest deadline first, without the ones the student said no to."""
    with connect() as db:
        rows = db.execute(MATCH + """
              AND s.id = :student_id
              AND NOT EXISTS (SELECT 1 FROM answers a
                              WHERE a.student_id = s.id AND a.notice_id = n.id AND a.answer = 'no')
            ORDER BY n.deadline IS NULL, n.deadline, n.id""",
            {"today": today or date.today().isoformat(), "student_id": student_id}).fetchall()
    return [r["notice_id"] for r in rows]


def students_for_notice(notice_id, today=None):
    with connect() as db:
        rows = db.execute(MATCH + " AND n.id = :notice_id ORDER BY s.id",
                          {"today": today or date.today().isoformat(), "notice_id": notice_id}).fetchall()
    return [r["student_id"] for r in rows]


def save_answer(student_id, notice_id, answer):
    with connect() as db:
        db.execute("""INSERT INTO answers VALUES (?, ?, ?)
                      ON CONFLICT(student_id, notice_id) DO UPDATE SET answer = excluded.answer""",
                   (student_id, notice_id, answer))


def stats():
    with connect() as db:
        one = lambda sql: db.execute(sql).fetchone()[0]
        return {"students": one("SELECT COUNT(*) FROM students WHERE step = 'done'"),
                "real notices": one("SELECT COUNT(*) FROM notices WHERE published = 1 AND demo = 0"),
                "demo notices": one("SELECT COUNT(*) FROM notices WHERE published = 1 AND demo = 1"),
                "interested": one("SELECT COUNT(*) FROM answers WHERE answer = 'interested'"),
                "not for me": one("SELECT COUNT(*) FROM answers WHERE answer = 'no'")}
