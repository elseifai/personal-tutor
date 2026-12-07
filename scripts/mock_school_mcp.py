"""Mock school MCP server: the contract the tutor expects from the school.

Run it, then set ``"school_mcp": {"url": "http://127.0.0.1:8765/mcp"}`` in
``data/system/school.json``::

    python scripts/mock_school_mcp.py            # port 8765
    python scripts/mock_school_mcp.py --port 9000

Every tool takes the student's identity (``email`` by default; see
``school_mcp.student_id_field``) and returns JSON. The school's real server
must answer only for that student. Sample data is the same for every student
so the flow can be tried before the real server is ready.
"""

from __future__ import annotations

import argparse
from datetime import date, timedelta

from mcp.server.fastmcp import FastMCP


def _day(offset: int) -> str:
    return (date.today() + timedelta(days=offset)).isoformat()


def build_server(port: int = 8765) -> FastMCP:
    server = FastMCP("school", host="127.0.0.1", port=port)

    @server.tool()
    def get_timetable(email: str) -> list[dict]:
        """Today's periods for the student: time, subject, teacher, topic taught."""
        return [
            {
                "time": "08:30",
                "subject": "Mathematics",
                "teacher": "Ms. Rao",
                "topic": "Fractions: adding unlike denominators",
            },
            {
                "time": "09:15",
                "subject": "Science",
                "teacher": "Mr. Iyer",
                "topic": "Photosynthesis",
            },
            {
                "time": "10:30",
                "subject": "English",
                "teacher": "Ms. D'Souza",
                "topic": "Reported speech",
            },
            {
                "time": "11:15",
                "subject": "Hindi",
                "teacher": "Mrs. Sharma",
                "topic": "Kabir ke dohe",
            },
            {
                "time": "12:30",
                "subject": "Social Science",
                "teacher": "Mr. Khan",
                "topic": "The Mughal Empire",
            },
        ]

    @server.tool()
    def get_homework(email: str) -> list[dict]:
        """Homework assigned and not yet past due, with completion status."""
        return [
            {
                "subject": "Mathematics",
                "task": "Exercise 2.3, questions 1-10",
                "due": _day(1),
                "status": "pending",
            },
            {
                "subject": "Science",
                "task": "Draw and label a leaf cross-section",
                "due": _day(2),
                "status": "pending",
            },
            {
                "subject": "English",
                "task": "Convert 10 sentences to reported speech",
                "due": _day(0),
                "status": "submitted",
            },
        ]

    @server.tool()
    def get_upcoming_tests(email: str) -> list[dict]:
        """Tests and exams in the next few weeks with the syllabus covered."""
        return [
            {
                "subject": "Mathematics",
                "name": "Unit test 2",
                "date": _day(5),
                "syllabus": ["Fractions", "Decimals"],
            },
            {
                "subject": "Science",
                "name": "Periodic test",
                "date": _day(9),
                "syllabus": ["Nutrition in plants", "Photosynthesis"],
            },
        ]

    @server.tool()
    def get_week_plan(email: str) -> dict:
        """What each subject will cover this week and next."""
        return {
            "this_week": {
                "Mathematics": "Fractions and decimals",
                "Science": "Nutrition in plants",
            },
            "next_week": {"Mathematics": "Data handling", "Science": "Nutrition in animals"},
        }

    return server


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    build_server(args.port).run(transport="streamable-http")


if __name__ == "__main__":
    main()
