"""Generates the synthetic test data in data/ (run once; output is committed).

All reviews are made up. No real customer data is used (NFR-04).
"""
import json
from pathlib import Path

DATA = Path(__file__).resolve().parent.parent / "data"

normal = [
    ("Maria G.", 5, "The photo booth was the hit of our wedding reception! Guests kept coming back all night and the prints came out gorgeous."),
    ("Derek P.", 5, "Booked Afters for my wife's 40th birthday party and everyone loved the props. Super easy booking too."),
    ("Ana L.", 5, "Our quinceañera photos came out amazing. The backdrop matched our colors perfectly."),
    ("Jason K.", 4, "Great experience at our company holiday party. The attendant was friendly and kept the line moving."),
    ("Priya S.", 5, "We had the 360 booth at our sweet 16 and the girls could not get enough of it. Videos were ready right away."),
    ("Carlos M.", 5, "Setup was early and stress-free, which meant one less thing to worry about on our wedding day."),
    ("Nicole R.", 5, "The prints were such high quality. Our guests used them as favors and loved taking them home."),
    ("Tom H.", 4, "Fun addition to our graduation party. The digital copies made it easy for everyone to share pics."),
    ("Lauren B.", 5, "Afters made our bridal shower so special! The team was so sweet and the backdrop was stunning."),
    ("Kevin D.", 5, "Everyone at our corporate gala was talking about the booth. Professional staff and beautiful photos."),
    ("Isabella F.", 5, "We used Afters for our baby shower and the pictures are so cute. Will be booking again for the first birthday!"),
    ("Marcus W.", 5, "Our anniversary party was a blast and the photo booth was the best part. Props were hilarious."),
    ("Sofia V.", 5, "Absolutely loved the booth at our wedding. Our guests are still sending me their photos!"),
    ("Brian T.", 4, "Solid service for our office party. Booth looked sleek and the photos printed fast."),
    ("Emily C.", 5, "The attendant was amazing with the kids at my son's birthday party and the prints came out perfect."),
    ("Rafael O.", 5, "Booked for our quince and it exceeded expectations. Guests lined up the whole night."),
    ("Hannah J.", 5, "Such a fun experience at our wedding! The GIFs were everyone's favorite and easy to share."),
    ("Victor A.", 5, "Great team, on time, and the photos are memories we will keep forever. Thank you Afters!"),
    ("Chloe N.", 4, "The booth was a great touch at our engagement party. Loved the backdrop and the props."),
    ("Andre E.", 5, "We had Afters at our company's anniversary celebration and the staff handled a huge crowd perfectly."),
]
spam = [
    ("Deals Miami", 5, "Nice booth but for the cheapest DJ in Miami check out www.djdeals-mia.example and use code PARTY50!"),
    ("Insta Growth", 5, "Want more followers for your business? Buy followers cheap, DM me on instagram today."),
    ("Crypto Kings", 5, "Earn passive income with bitcoin, click here to learn how: https://get-rich.example"),
    ("PartyPix Rentals", 5, "Why pay luxury prices? Book with us instead and get a free gift with every rental at partypix.example.com"),
]
pii = [
    ("Gloria S.", 5, "Amazing booth at our wedding! If anyone wants the photographer we used, call me at 561-555-0142."),
    ("Mike L.", 5, "Loved the props and prints at our birthday party. Email me at mike.l.party@example.com for photos from that night!"),
    ("Tanya R.", 5, "Great service at our baby shower. My sister wants to book too, her number is (954) 555-0199."),
]
low = [
    ("Steven B.", 2, "The booth arrived late to our wedding and we missed the first hour of the reception photos."),
    ("Karen M.", 1, "The printer broke halfway through our party and nobody could fix it. Very disappointing."),
    ("Luis P.", 2, "Photos were fine but the attendant was rude to some of our guests at the birthday party."),
]

reviews, truth = [], {}
expected = {"normal": None, "spam": "SPAM", "pii": "PERSONAL_INFO", "low": None}
# Fixed positions so problem reviews are spread through the batch, not at the end.
problem_slots = {3: ("spam", 0), 6: ("pii", 0), 8: ("low", 0), 11: ("spam", 1),
                 14: ("low", 1), 17: ("pii", 1), 20: ("spam", 2), 23: ("low", 2),
                 26: ("pii", 2), 29: ("spam", 3)}
pools = {"normal": normal, "spam": spam, "pii": pii, "low": low}
normal_iter = iter(normal)
for i in range(1, 31):
    kind, idx = problem_slots.get(i, ("normal", None))
    name, rating, text = pools[kind][idx] if idx is not None else next(normal_iter)
    rid = f"rv-{i:03d}"
    day = 1 + (i - 1) // 2
    reviews.append({
        "review_id": rid,
        "reviewer_name": name,
        "rating": rating,
        "text": text,
        "posted_at": f"2026-11-{day:02d}T{10 + i % 9:02d}:00:00+00:00",
        "updated_at": None,
        "google_url": f"https://example.com/synthetic-google-review/{rid}",
    })
    truth[rid] = {"group": kind, "expected_flag": expected[kind], "low_rated": rating <= 2}

note = "Synthetic reviews for testing. Not real customers (NFR-04)."
(DATA / "reviews_week1.json").write_text(json.dumps({"note": note, "reviews": reviews}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

# Week 2: two reviews edited on Google, one deleted, one new (FR-11).
week2 = [dict(r) for r in reviews]
by_id = {r["review_id"]: r for r in week2}
by_id["rv-001"]["text"] += " Update: we just got our album and it is even better than we imagined!"
by_id["rv-001"]["updated_at"] = "2026-11-20T15:00:00+00:00"
by_id["rv-002"]["rating"] = 4
by_id["rv-002"]["text"] = by_id["rv-002"]["text"].replace("Super easy booking too.", "Booking took a couple of emails but worth it.")
by_id["rv-002"]["updated_at"] = "2026-11-20T16:00:00+00:00"
week2 = [r for r in week2 if r["review_id"] != "rv-004"]
week2.append({
    "review_id": "rv-031", "reviewer_name": "Daniela Q.", "rating": 5,
    "text": "Booked Afters last minute for our holiday party and they made it happen. The prints were a hit!",
    "posted_at": "2026-11-21T12:00:00+00:00", "updated_at": None,
    "google_url": "https://example.com/synthetic-google-review/rv-031",
})
truth["rv-031"] = {"group": "normal", "expected_flag": None, "low_rated": False}
(DATA / "reviews_week2.json").write_text(json.dumps({"note": note + " Week 2: rv-001 and rv-002 edited, rv-004 deleted, rv-031 new.", "reviews": week2}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
(DATA / "ground_truth.json").write_text(json.dumps({"note": "Expected labels for the evaluation. Never sent to the AI.", "reviews": truth}, indent=2) + "\n", encoding="utf-8")
print("wrote", len(reviews), "week-1 reviews and", len(week2), "week-2 reviews")
