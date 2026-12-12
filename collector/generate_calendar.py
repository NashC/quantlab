"""Export a bounded session calendar from QuantLab's locked exchange-calendars."""
from pathlib import Path

import exchange_calendars


def main():
    calendar = exchange_calendars.get_calendar("XNYS", start="2025-01-01", end="2029-01-05")
    dates = [s.date().isoformat() for s in calendar.sessions]
    Path(__file__).with_name("xnys.txt").write_text("\n".join(dates) + "\n", encoding="ascii")


if __name__ == "__main__":
    main()
