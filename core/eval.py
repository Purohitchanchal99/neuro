"""Run basic_questions.txt through the system and save results.csv for doctors to rate.
   Usage: python eval.py   (Ollama must be running and ingest.py already done)"""
import csv
from app import chat, ChatIn

qs = [l.strip() for l in open("basic_questions.txt", encoding="utf-8") if l.strip()]
with open("results.csv", "w", newline="", encoding="utf-8-sig") as f:
    w = csv.writer(f)
    w.writerow(["question", "answer", "sources", "doctor_rating (good/ok/bad)", "doctor_comment"])
    for q in qs:
        r = chat(ChatIn(message=q))
        w.writerow([q, r["reply"], "; ".join(r.get("sources", [])), "", ""])
        print("done:", q)
print("Saved results.csv. Doctors: fill the last two columns.")
