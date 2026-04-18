#!/usr/bin/env python3
"""
Populate sample FAQ content for Retail, Banking, Healthcare, and SaaS knowledge bases.
Run from backend dir: python scripts/populate_all_kb_sample_data.py
Requires backend running at http://localhost:8000
"""

import json
import urllib.request
import urllib.error
import sys

API_BASE = "http://localhost:8000/api/knowledge"

# Retail Support KB - returns, shipping, store locator, product FAQs
RETAIL_FAQ = [
    {"question": "What is your return policy?", "answer": "We offer a 30-day return policy for most items in unused condition with original packaging. Refunds are processed within 5-7 business days after we receive the item."},
    {"question": "How can I track my order?", "answer": "Once your order ships, you'll receive an email with a tracking number. You can also track your order by logging into your account and visiting the Order History section."},
    {"question": "Do you offer free shipping?", "answer": "Yes. We offer free standard shipping on orders over $50. Express shipping is available for an additional fee."},
    {"question": "Where is the nearest store?", "answer": "You can find our store locations using the Store Locator on our website. Enter your city or ZIP code to see the nearest retail locations and their hours."},
    {"question": "How do I exchange an item?", "answer": "To exchange an item, start a return in your account, select 'Exchange' and choose the new size or product. We'll ship the replacement once we receive your return."},
    {"question": "What payment methods do you accept?", "answer": "We accept all major credit cards, debit cards, PayPal, and Apple Pay. Some stores also accept gift cards and store credit."},
    {"question": "How long does shipping take?", "answer": "Standard shipping typically takes 5-7 business days. Express shipping takes 2-3 business days. Delivery times may vary by location."},
    {"question": "Can I cancel or modify my order?", "answer": "You can cancel or modify your order within 1 hour of placing it from your account. After that, contact us and we'll try to accommodate changes if the order hasn't shipped."},
]

# Banking & Finance KB - accounts, cards, loans, compliance
BANKING_FAQ = [
    {"question": "How do I open a new account?", "answer": "You can open an account online in minutes with a valid ID and proof of address. Visit our Open an Account page, choose the account type, and complete the verification steps."},
    {"question": "How do I reset my online banking password?", "answer": "Go to the login page and click 'Forgot Password.' Enter your username or email and follow the link sent to you to create a new password securely."},
    {"question": "What are the fees for my account?", "answer": "Fee details depend on your account type. You can view your account fee schedule in the Account Details section after logging in, or refer to the Fee Schedule document on our website."},
    {"question": "How do I report a lost or stolen card?", "answer": "Report a lost or stolen card immediately by calling the number on the back of your card or through the Card Services section in online banking. We'll block the card and issue a replacement."},
    {"question": "What are the interest rates on personal loans?", "answer": "Personal loan rates vary by creditworthiness and term. Current rates are published on our Loans page. You can get a personalized rate quote by applying online without affecting your credit score."},
    {"question": "How do I set up automatic payments?", "answer": "Log in to online banking, go to Bill Pay or Payments, and add your payee. You can schedule one-time or recurring payments and choose the payment date."},
    {"question": "Is my account insured?", "answer": "Yes. Deposits are insured by the FDIC (or equivalent) up to the maximum allowed per depositor per institution. You can confirm coverage on our website or at any branch."},
    {"question": "How do I order a replacement card?", "answer": "You can order a replacement card from the Card Services section in online or mobile banking. Standard delivery is 7-10 business days; expedited delivery may be available for a fee."},
]

# Healthcare Support KB - appointments, insurance, general health
HEALTHCARE_FAQ = [
    {"question": "How do I book an appointment?", "answer": "You can book an appointment online through the Patient Portal, by calling our scheduling line, or through the mobile app. Same-day appointments may be available for urgent needs."},
    {"question": "Do you accept my insurance?", "answer": "We accept most major insurance plans. You can check whether we're in network for your plan on our Insurance page or by calling our billing office with your insurance details."},
    {"question": "How do I get my prescription refilled?", "answer": "Request refills through the Patient Portal, our automated refill line, or by contacting your pharmacy. Allow 24-48 hours for processing. Some medications require a follow-up before refill."},
    {"question": "What should I bring to my first visit?", "answer": "Bring a valid ID, your insurance card, a list of current medications, and any relevant medical records or imaging. Please arrive 15 minutes early to complete registration."},
    {"question": "How do I access my medical records?", "answer": "You can view and download your medical records through the Patient Portal. For full records or to send them to another provider, submit a records release form to our medical records department."},
    {"question": "What is your cancellation policy?", "answer": "We ask that you cancel or reschedule at least 24 hours in advance. Late cancellations or no-shows may be subject to a fee. You can cancel online or by calling our office."},
    {"question": "Do you offer telehealth visits?", "answer": "Yes. We offer video and phone visits for many appointment types. Schedule a telehealth visit like a regular appointment; you'll receive a link or call at your appointment time."},
    {"question": "Who do I call for billing questions?", "answer": "Contact our Billing Department during business hours. You can also view statements and pay bills online through the Patient Portal."},
]

# SaaS Support KB - billing, features, troubleshooting
SAAS_FAQ = [
    {"question": "How do I upgrade or change my plan?", "answer": "Go to Settings > Billing in your account. Select the plan you want and confirm. Changes usually take effect immediately; prorated credits or charges may apply."},
    {"question": "How do I cancel my subscription?", "answer": "You can cancel from Settings > Billing. Cancellation takes effect at the end of your current billing period. You keep access until then. No refunds for partial periods."},
    {"question": "Where can I download my invoice?", "answer": "Invoices are available under Settings > Billing > Invoices. You can view and download PDFs for any past billing period."},
    {"question": "How do I add or remove users?", "answer": "Admins can add users from Settings > Team. Invite by email; they'll get a link to join. To remove a user, open Team, find the user, and choose Remove. Their access is revoked immediately."},
    {"question": "Why am I getting a login error?", "answer": "Common causes: wrong email or password, account locked after failed attempts, or SSO required. Reset your password from the login page or contact your admin if you use SSO."},
    {"question": "How do I enable two-factor authentication?", "answer": "Go to Settings > Security and follow the 2FA setup. You can use an authenticator app or SMS. We recommend an app for better security."},
    {"question": "How do I export my data?", "answer": "Use Settings > Data & Privacy > Export Data to request an export. You'll receive a link to download your data in a standard format. Large exports may take up to 24 hours."},
    {"question": "What are the system requirements?", "answer": "We support current versions of Chrome, Firefox, Safari, and Edge. Mobile apps are available for iOS and Android. A stable internet connection is required; we recommend at least 5 Mbps."},
]

KB_SAMPLE_DATA = [
    ("Retail Support KB", "Retail – Returns, shipping & store locator", RETAIL_FAQ),
    ("Banking & Finance KB", "Banking – Accounts, cards & loans", BANKING_FAQ),
    ("Healthcare Support KB", "Healthcare – Appointments & insurance", HEALTHCARE_FAQ),
    ("SaaS Support KB", "SaaS – Billing & troubleshooting", SAAS_FAQ),
]


def api_get(path: str) -> dict:
    req = urllib.request.Request(f"{API_BASE}{path}", method="GET")
    req.add_header("Accept", "application/json")
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.loads(resp.read().decode())


def api_post(path: str, data: dict) -> dict:
    body = json.dumps(data).encode("utf-8")
    req = urllib.request.Request(
        f"{API_BASE}{path}",
        data=body,
        method="POST",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=120) as resp:
        return json.loads(resp.read().decode())


def main():
    print("Fetching knowledge bases...")
    try:
        data = api_get("/bases")
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        print(f"Error: API returned {e.code}: {body}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"Error: Could not reach API at {API_BASE}. Is the backend running?", file=sys.stderr)
        sys.exit(1)

    items = data.get("items") or []
    name_to_kb = {(k.get("name") or "").strip(): k for k in items}

    for kb_display_name, source_name, entries in KB_SAMPLE_DATA:
        kb = name_to_kb.get(kb_display_name)
        if not kb:
            print(f'  [skip] Knowledge base "{kb_display_name}" not found.')
            continue
        kb_id = kb["id"]
        print(f'  Populating "{kb_display_name}" (id={kb_id}) with {len(entries)} FAQ entries...')
        try:
            result = api_post(
                f"/bases/{kb_id}/sources/faq",
                {"name": source_name, "entries": entries},
            )
            print(f'    [ok] Source id={result.get("id")} chunks={result.get("chunk_count", 0)}')
        except urllib.error.HTTPError as e:
            body = e.read().decode() if e.fp else ""
            print(f"    [error] {e.code}: {body[:200]}", file=sys.stderr)
        except Exception as e:
            print(f"    [error] {e}", file=sys.stderr)

    print("Done.")


if __name__ == "__main__":
    main()
