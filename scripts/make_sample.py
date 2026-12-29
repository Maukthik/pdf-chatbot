"""Builds static/sample-handbook.pdf. The company and its policies are invented.
Run:  python scripts/make_sample.py   (needs reportlab)"""
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table

BODY = ParagraphStyle("body", fontName="Times-Roman", fontSize=11.5, leading=17, spaceAfter=10)
HEAD = ParagraphStyle("head", fontName="Helvetica-Bold", fontSize=19, leading=24, spaceAfter=16)

PAGES = [
    ("Larkfield Tools staff handbook", [
        "This handbook applies to everyone employed by Larkfield Tools from 1 April 2026. Larkfield Tools is an invented company, and this document exists only to demonstrate the PDF chatbot.",
        "It covers working hours, leave, expenses, equipment, security and what happens when you leave. If a policy here conflicts with your signed contract, the contract applies.",
        "Questions about anything in this handbook go to the People team at people@larkfield.example. They reply within two working days."]),
    ("Working hours", [
        "A full-time week is 37.5 hours. Core hours are 10:30 to 15:30, when everyone is expected to be reachable. You choose when to work the rest.",
        "Warehouse staff work fixed shifts instead of core hours. Shifts are published three weeks ahead, and swaps need the shift lead's agreement at least 24 hours before the shift starts.",
        "Overtime is voluntary. It is paid at 1.5 times your hourly rate on weekdays and 2 times on Sundays and public holidays."]),
    ("Annual leave", [
        "Full-time staff receive 26 days of paid leave a year, plus public holidays. Part-time staff receive the same amount in proportion to their hours.",
        "You can carry up to 5 unused days into the next leave year. Carried days expire on 30 June.",
        "Request leave of a week or longer at least four weeks in advance. Shorter breaks need one week's notice. Managers answer within three working days, and a request with no answer after that counts as approved."]),
    ("Sick leave", [
        "If you are ill, tell your manager before 09:30 on the first day. A message is enough.",
        "You do not need a doctor's note for the first 7 calendar days. From day 8 we need a note, and a new one whenever it runs out.",
        "Sick pay is full salary for the first 8 weeks in any 12 months, then half salary for the next 8 weeks."]),
    ("Parental leave", [
        "Every new parent, including adoptive parents, can take 20 weeks at full pay, whatever their gender. This applies after six months of employment.",
        "Leave can be split into up to three blocks and must be used before the child's second birthday.",
        "For the first month back you can work 80 percent of your hours at full pay."]),
    ("Travel and expenses", [
        "Submit claims within 60 days of spending the money. Approved claims are paid with the next monthly salary.",
        "Receipts are required for anything over 15 euros. The daily limits below apply when you travel for work.",
        Table([["Expense", "Daily limit"], ["Meals", "48 euros"], ["Hotel, standard city", "140 euros"],
               ["Hotel, London, Paris or Zurich", "210 euros"], ["Own car", "0.42 euros per kilometre"]],
              style=[("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"), ("LINEBELOW", (0, 0), (-1, -1), .5, "#999999"),
                     ("FONTSIZE", (0, 0), (-1, -1), 11), ("BOTTOMPADDING", (0, 0), (-1, -1), 7)], hAlign="LEFT"),
        Spacer(1, 14),
        "Train travel is second class. First class is allowed for journeys over four hours."]),
    ("Equipment", [
        "You choose a laptop when you join and can replace it after 36 months. Repairs before then are free, unless the same kind of accident happens twice in a year.",
        "Remote staff also receive a one-time allowance of 450 euros for a desk, chair or screen. Items bought with it are yours to keep after 12 months."]),
    ("Information security", [
        "Report a lost or stolen device to security@larkfield.example within one hour of noticing, at any time of day. You will not be disciplined for reporting quickly.",
        "Two-step sign-in is required on every work account. Never share a password, including with the IT team, who will never ask for one.",
        "Customer data must stay in approved systems. Do not paste it into personal accounts or tools that IT has not reviewed."]),
    ("Learning", [
        "Each person has a learning budget of 1,200 euros a year for courses, books and conferences. It does not roll over.",
        "You may also use two working days per quarter for learning. Agree the dates with your manager.",
        "If a single course costs more than 2,000 euros and you leave within a year of finishing it, you repay half."]),
    ("Leaving Larkfield", [
        "The notice period is one month during your first two years and two months after that. During the three-month probation period it is two weeks.",
        "Unused leave is paid out with your final salary. Return equipment within 10 days of your last day; we send a prepaid box.",
        "Your work account closes at 18:00 on your last day, so save personal files before then."]),
]


def footer(canvas, doc):
    canvas.setFont("Helvetica", 9)
    canvas.drawRightString(A4[0] - 70, 40, str(doc.page))


story = []
for title, blocks in PAGES:
    story += [Paragraph(title, HEAD), *(Paragraph(b, BODY) if isinstance(b, str) else b for b in blocks), PageBreak()]
out = Path(__file__).parent.parent / "static" / "sample-handbook.pdf"
SimpleDocTemplate(str(out), pagesize=A4, title="Larkfield Tools staff handbook", author="Larkfield Tools (fictional)",
                  leftMargin=70, rightMargin=70, topMargin=80).build(story[:-1], onFirstPage=footer, onLaterPages=footer)
