"""Build the sample files for the "Try sample files" button.

Run: uv run python scripts/make_demo_pack.py

Brightline Studio is a fictional company. The handbook and the leave records are invented
sample data for the demo; the documents say so on their first lines.
"""

from pathlib import Path

import pymupdf

OUT = Path(__file__).resolve().parents[1] / "demo"

CSS = """
* { font-family: sans-serif; }
body { font-size: 10.5pt; line-height: 1.45; color: #1f2333; }
h1 { font-size: 22pt; margin: 0 0 4pt 0; color: #2b2f7a; }
h2 { font-size: 13pt; margin: 16pt 0 4pt 0; color: #2b2f7a; }
p { margin: 0 0 6pt 0; }
.note { font-size: 9pt; color: #6b6f80; margin-bottom: 14pt; }
li { margin-bottom: 3pt; }
"""

HTML = """
<h1>Brightline Studio: Employee Handbook</h1>
<p class="note">Version 2.1. Fictional sample document for the AskDocs demo.
Brightline Studio is not a real company.</p>

<h2>1. About this handbook</h2>
<p>This handbook applies to all full-time and part-time employees of Brightline Studio.
If your employment contract says something different, your contract takes priority.</p>

<h2>2. Working hours</h2>
<p>The standard working week is 40 hours, Monday to Friday. Core hours are 10:00 to 15:00:
everyone should be available during core hours. You may start work at any time between
07:30 and 10:00.</p>

<h2>3. Overtime</h2>
<p>Overtime must be approved by your manager in advance. Approved overtime is paid at 1.5 times
the normal hourly rate on weekdays and 2 times the hourly rate on public holidays.
No employee may work more than 20 overtime hours per month.</p>

<h2>4. Annual leave</h2>
<p>Full-time employees receive 25 days of paid annual leave per calendar year. Part-time
employees receive annual leave in proportion to their contracted hours.</p>
<p>Up to 5 unused days can be carried over to the next year. Carried-over days must be used
by 31 March, otherwise they expire.</p>
<p>Requests for 3 or more consecutive days must be submitted at least 2 weeks in advance
through the HR portal.</p>

<h2>5. Sick leave</h2>
<p>Employees receive up to 10 days of paid sick leave per year. Please inform your manager
before 09:30 on the first day of absence. A medical certificate is required for absences
longer than 2 consecutive days.</p>

<h2>6. Parental leave</h2>
<p>The primary caregiver receives 16 weeks of paid parental leave. The secondary caregiver
receives 4 weeks of paid parental leave. Parental leave must be taken within 12 months of
the birth or adoption.</p>

<h2>7. Remote work</h2>
<p>After probation, employees may work remotely up to 2 days per week. Remote days must be
agreed with your team lead. Remote work is not possible on Mondays, which are team planning
days.</p>

<h2>8. Probation and notice period</h2>
<p>New employees have a probation period of 3 months. During probation, either side may end
the contract with 1 week of notice. After probation, the notice period is 1 month.</p>

<h2>9. Expenses</h2>
<p>Expense claims must be submitted within 30 days, with a receipt. During business travel,
meals are reimbursed up to EUR 40 per day. Flights shorter than 6 hours are booked in economy
class.</p>

<h2>10. Equipment</h2>
<p>Every employee receives a laptop. Equipment must be returned within 5 working days after
the last day of employment.</p>
"""

LEAVE_COLUMNS = (
    "employee,department,contract,annual_leave_taken,carried_over_days,"
    "sick_days,remote_days_per_week,overtime_hours_last_month\n"
)
LEAVE_ROWS = """Amira Haddad,Design,full-time,18,2,3,2,6
Ben Carter,Engineering,full-time,27,5,1,2,24
Chloe Martin,Engineering,full-time,22,0,12,1,10
Daniel Okafor,Sales,full-time,25,3,4,0,18
Elena Rossi,Design,part-time,12,1,2,1,0
Farid Nasser,Engineering,full-time,20,4,0,3,22
Grace Lee,Marketing,full-time,15,0,5,2,4
Hugo Silva,Sales,full-time,29,5,2,1,8
Isha Patel,Engineering,full-time,24,2,6,2,15
Jonas Weber,Operations,full-time,10,0,1,0,12
Kara Nguyen,Marketing,part-time,9,0,0,1,0
Liam Brooks,Operations,full-time,21,1,8,2,19
Maya Cohen,Design,full-time,23,5,3,2,9
Noah Fischer,Engineering,full-time,19,0,11,2,26
Olivia Grant,Sales,full-time,16,2,2,1,14
"""


def build_handbook(path: Path) -> None:
    story = pymupdf.Story(html=HTML, user_css=CSS)
    writer = pymupdf.DocumentWriter(str(path))
    mediabox = pymupdf.paper_rect("a4")
    where = pymupdf.Rect(60, 60, mediabox.width - 60, mediabox.height - 60)
    more = True
    while more:
        device = writer.begin_page(mediabox)
        more, _ = story.place(where)
        story.draw(device)
        writer.end_page()
    writer.close()


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    build_handbook(OUT / "brightline-handbook.pdf")
    csv = LEAVE_COLUMNS + LEAVE_ROWS
    (OUT / "brightline-leave-records.csv").write_text(csv, encoding="utf-8", newline="\n")
    print("Wrote", *sorted(p.name for p in OUT.iterdir()))
