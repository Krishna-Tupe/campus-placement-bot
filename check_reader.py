"""Reads every demo notice with the LLM and compares it with the correct answer."""
import json
from datetime import date

from notice_reader import read_notice

TODAY = date(2026, 12, 4)  # the demo notices were written for this day


def same(key, got, want):
    if isinstance(want, list):
        return sorted(got) == sorted(want)
    if key in ("company", "role") and got and want:
        a, b = got.lower().strip(" ."), want.lower().strip(" .")
        return a in b or b in a
    return got == want


if __name__ == "__main__":
    right = total = 0
    for item in json.load(open("demo_notices.json", encoding="utf-8")):
        got = read_notice(item["text"], TODAY)
        wrong = {k: f"got {got[k]!r}, want {v!r}" for k, v in item["answer"].items() if not same(k, got[k], v)}
        total += len(item["answer"])
        right += len(item["answer"]) - len(wrong)
        print(item["answer"]["company"], "OK" if not wrong else wrong)
    print(f"\n{right} of {total} details correct ({100 * right / total:.0f}%) on made-up demo notices")
