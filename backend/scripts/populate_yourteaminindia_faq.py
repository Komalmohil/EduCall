#!/usr/bin/env python3
"""
Populate the "Your Team In India" knowledge base with FAQs from
https://www.yourteaminindia.com/faq

Run from backend dir: python scripts/populate_yourteaminindia_faq.py
Requires backend API running on http://localhost:8000
"""

import json
import urllib.request
import urllib.error
import sys

API_BASE = "http://localhost:8000/api/knowledge"

# FAQs extracted from https://www.yourteaminindia.com/faq
FAQ_ENTRIES = [
    {
        "question": "How can I hire developers from India through Your Team in India?",
        "answer": "If you need to hire dedicated developers from Your Team in India, we bring you a highly transparent process. You begin by sharing your technical requirements and team size. Based on your requirements, we shortlist the best-matched candidates from our in-house talent pool. You can then interview and assess the developers before making a final selection. Once approved, we proceed with onboarding. We ensure that you can start working with your remote developer or team within 3-5 business days."
    },
    {
        "question": "Can I interview and shortlist developers myself?",
        "answer": "Yes! You have complete control over the selection process. We bring you vetted profiles that are carefully selected to meet your requirements. You can review their resumes and conduct interviews. Based on the requirements, you can then assign test tasks if required. Only after your approval, we begin with the onboarding to ensure you hire the right talent for your needs."
    },
    {
        "question": "What skill sets and technology stacks are available for hire?",
        "answer": "We bring you a broad range of professionals trained across trending tech-stack, including: Frontend (Angular, React, Vue.js), Backend (Node.js, PHP, Java, .NET, Python), Mobile (iOS, Android, Flutter, React Native), Full-Stack Developers. We also have DevOps Engineers, QA (manual & automation), UI/UX Designers, business analysts, Scrum Masters, and Project Managers. It is entirely your decision whether you need a dedicated IT team or build a cross-functional team tailored to your specific project needs."
    },
    {
        "question": "Are your developers full-time employees or freelancers?",
        "answer": "All developers at Your Team in India are our full-time, in-house employees. We never outsource work to freelancers or third-party contractors. We have our professionals hired full-time to ensure consistent quality. Besides, it helps us to achieve accountability and confidentiality across all engagements."
    },
    {
        "question": "How quickly can I onboard a developer or team?",
        "answer": "Once you have finalized your team, we can work on onboarding in as little as 3 to 5 business days. We maintain a strong internal bench of developers across various technologies. It helps us to deploy resources quickly and reliably, which is typically not possible with traditional recruitment channels."
    },
    {
        "question": "Do you offer trial periods or test engagements?",
        "answer": "Yes, we understand our clients. Besides, we value their time and money. Therefore, we offer you short-term and low-risk engagements, accompanied by a 7-day free trial. During this time, you can evaluate a developer's performance before making a long-term commitment. Additionally, if you are not happy with the performance of your developer at any point in time, we can assist you with replacements."
    },
    {
        "question": "Do your developers communicate well in English?",
        "answer": "Absolutely. All our developers go through a communication assessment. They are proficient in English and have experience working with international clients. Additionally, our developers are well-equipped to handle daily stand-ups and collaborative sessions."
    },
    {
        "question": "Will there be a time zone overlap for daily communication?",
        "answer": "Yes, especially for clients in the US, UK, and Europe. We ensure a minimum of 3 to 4 hours of time zone overlap with your working hours (IST 10 AM – 7 PM). If needed, we can adjust developers' schedules to accommodate your time zone for meetings, sprint reviews, and project syncs."
    },
    {
        "question": "What if the developer doesn't meet expectations?",
        "answer": "We offer a seamless replacement policy for resources. If you are not satisfied with the performance of a developer, we will provide an immediate replacement at no additional cost. Our goal is to ensure your team's success and long-term satisfaction."
    },
    {
        "question": "What is an offshore development team?",
        "answer": "An offshore development team is an extension of your in-house team. It is built and managed remotely in a cost-effective location, such as India. At Your Team in India, we help you establish a dedicated team of skilled professionals who work exclusively on your project. These professionals adhere to your processes, tools, and timelines. It gives you full control while eliminating the overhead of local hiring and infrastructure setup."
    },
    {
        "question": "How is an offshore team different from traditional outsourcing?",
        "answer": "Unlike traditional outsourcing, where you hand over the entire project to a third party, an offshore development team works as your remote extension. It is a facility fully aligned with your goals, methodology, and delivery standards. It means you retain control over tasks and communication. Besides, you oversee the team structure while we take care of infrastructure, HR, payroll, and compliance."
    },
    {
        "question": "What team roles can I include (developers, QA, PM, etc.)?",
        "answer": "You can build a comprehensive team that goes beyond just developers. We provide access to a wide range of roles, including: Frontend & Backend Developers, Full-Stack Engineers, QA Engineers (Manual & Automation), UI/UX Designers, DevOps Specialists, Project Managers & Scrum Masters, Business Analysts. We help you structure a team based on your product roadmap and delivery goals."
    },
    {
        "question": "Can I build a multi-functional team across various tech stacks?",
        "answer": "Yes. Your Team in India specializes in building cross-functional teams tailored to your technical and domain-specific requirements. Whether you need a mix of Node.js, React, Python, Flutter, DevOps, and QA, we can assemble the right talent pool under one cohesive team."
    },
    {
        "question": "How do you ensure team integration with my in-house staff?",
        "answer": "We prioritize seamless integration from the very beginning. Our developers work on your preferred tools (e.g., Jira, Slack, GitHub) while aiming for daily stand-ups. They are proficient at following clients' delivery methodologies (e.g., Agile, Scrum, Kanban). We also ensure timezone overlap and communication protocols that mirror your internal culture. It means your offshore team feels exactly like an in-house extension."
    },
    {
        "question": "Can I scale my team up or down as needed?",
        "answer": "Absolutely. Flexibility is a key advantage of the offshore development team model. You can easily scale your team up or down based on project phases. Additionally, you can adjust requirements based on funding rounds or other changes. The process works without incurring HR, legal, or administrative overhead."
    },
    {
        "question": "Is the offshore team model suited for startups and product companies?",
        "answer": "Yes. The offshore development team model is ideal for startups and product-driven companies. The model enables rapid building, iteration, and scaling. When you hire offshore developers, you can avoid burning capital on local hires and infrastructure. Also, we empower you to access top Indian talent, maintain delivery speed, and stay lean as you grow."
    },
    {
        "question": "What is the Dedicated Development Team model?",
        "answer": "The Dedicated Development Team model is a long-term collaboration setup where we build a remote team of skilled professionals. It works exclusively on your business's behalf while you get full control over the team's tasks, priorities, and development process. Meanwhile, we handle infrastructure, HR, legal compliance, and administrative support. This model offers agility and continuity in alignment with your in-house workflows."
    },
    {
        "question": "How is it different from staff augmentation or outsourcing?",
        "answer": "In staff augmentation, developers are temporarily added to your internal team with minimal ownership and accountability. In traditional outsourcing, the vendor delivers the project independently. In contrast, the Dedicated Development team model provides a dedicated, full-time team aligned with the project, culture, and goals. It means you manage the team like your own employees to ensure consistency. The model helps you yield more accountability in long-term engagement. The arrangement works best for scaling products or maintaining legacy systems."
    },
    {
        "question": "Who manages the dedicated team — me or Your Team in India?",
        "answer": "You manage the dedicated team directly. You decide everything from task allocation to daily priorities, project workflows, and development sprints. However, we handle all backend support. Our team handles hiring, onboarding, payroll, compliance, retention, and IT infrastructure, allowing you to focus entirely on delivery."
    },
    {
        "question": "What is an Offshore Development Center (ODC)?",
        "answer": "An Offshore Development Center (ODC) is a remote development facility. It acts as an extension of your internal IT or engineering department, located in a strategic offshore location, such as India. At Your Team in India, we help you build your own cost-effective, full-time offshore team. The team works exclusively on your product or services. At the same time, we manage infrastructure, operations, compliance, and local HR support."
    },
    {
        "question": "How is an ODC different from a dedicated team?",
        "answer": "A dedicated team provides you access to full-time developers who work exclusively on your project while operating within our operational framework. An Offshore Development Center or ODC, on the other hand, is more infrastructure-driven. It replicates your in-house processes and culture. It works with the goal of creating a long-term offshore base. The setup includes access to exclusive office space, branding, extended roles (including HR, admin, and finance), and greater operational control."
    },
    {
        "question": "Do I need to register a legal entity in India to set up an ODC?",
        "answer": "No. One of the biggest advantages of setting up an ODC with Your Team in India is that you do not need to form a legal entity in India. We act as your local partner, handling all legal, financial, and regulatory compliance. It allows you to operate smoothly without the need to establish a formal business presence."
    },
    {
        "question": "How long does it take to set up an ODC?",
        "answer": "Typically, we can help you set up and operationalize your Offshore Development Center within 4 to 6 weeks. Depending on the size and complexity of the team, we help you establish the required infrastructure. We follow a rapid onboarding and phased scale-up model to get the operations running quickly and smoothly."
    },
    {
        "question": "What is a Virtual Captive Center (VCC)?",
        "answer": "A Virtual Captive Center (VCC) is a customized offshore delivery model. Your Team in India builds and operates a dedicated team under your brand, without requiring you to set up a legal entity in India. It combines the benefits of in-house control and offshore cost efficiency. The team works exclusively for your business. Our professionals align with your processes and integrate into your company culture, making it your extended branch in India."
    },
    {
        "question": "Who owns the team in a Virtual Captive Center setup?",
        "answer": "While Your Team in India is the official employer on record, the team works exclusively under your ownership. The developers use your tools, brand identity, and workflows. You control tasks, priorities, project direction, and team growth, just as you would with an in-house team. Note: The intellectual property, source code, and knowledge generated by the team are fully owned by you."
    },
    {
        "question": "What is the Build-Operate-Transfer (BOT) model?",
        "answer": "The Build-Operate-Transfer (BOT) model is a strategic offshore engagement model. Under this, Your Team in India helps you set up and manage a dedicated development center for a given time period. Once you have your facility established, you can later take it over as your own. We build your team and infrastructure while operating under your guidance. Once you are ready, we transfer full ownership to your new legal entity in India. The transition involves team, process, assets, and everything agreed during the initial stage of engagement."
    },
    {
        "question": "What are the three key stages in the BOT process?",
        "answer": "The BOT model includes three clear phases: Build – We set up the offshore team and infrastructure. We define processes to meet compliance goals aligned to your business needs. Operate – We manage day-to-day operations, including talent management. We handle delivery, HR, and admin tasks while you maintain project control. Transfer – Once you are ready, we will transfer all legal rights. These include teams and infrastructure for your newly formed subsidiary in India."
    },
    {
        "question": "What hiring models do you offer?",
        "answer": "Your Team in India offers three primary engagement models: Staff Augmentation – Add vetted developers to your in-house team on a short-term or mid-term basis. Dedicated Development Team – A full-time team exclusively working for your long-term business goals. Offshore Development Center (ODC) – A scalable extension of your tech team with end-to-end operational support. We also support flexible hiring formats, including project-based and hybrid setups."
    },
    {
        "question": "Can I hire developers on an hourly, part-time, or full-time basis?",
        "answer": "Yes. We offer multiple engagement options to suit your budget and project requirements: Hourly – Ideal for small tasks, bug fixes, or PoCs. Part-time – For mid-sized or support projects. Full-time – For ongoing product development or dedicated team needs. All models come with transparent pricing and zero recruitment fees."
    },
    {
        "question": "Is there a minimum contract duration?",
        "answer": "We recommend a minimum of 3 months for full-time or dedicated engagements. The arrangement helps to ensure knowledge transfer and performance consistency. However, for hourly or short-term tasks, we support flexible, no-lock-in contracts. It helps you get started quickly without long-term commitment."
    },
    {
        "question": "What is the cost of hiring a developer in India?",
        "answer": "The cost of hiring a software developer in India through Your Team in India typically ranges between $16–$40 per hour (USD) or $2400–$6400 per month. The cost may vary depending on the developer's experience, technology stack, and role. Hiring senior specialists (e.g., architects, DevOps, solution leads) may cost more. But it still offers significant savings compared to onshore hiring."
    },
    {
        "question": "Is your pricing transparent and fixed?",
        "answer": "Absolutely. Our pricing is 100% transparent with no hidden costs. You receive a detailed breakdown of developer cost, infrastructure, and management support upfront. Additionally, we offer fixed monthly or hourly billing models, depending on the type of engagement."
    },
    {
        "question": "How do you protect our IP and confidential business information?",
        "answer": "At Your Team in India, intellectual property (IP) protection and data confidentiality are our top priorities. All client-specific code, documentation, and assets remain your sole property. We implement robust physical, digital, and legal safeguards. Whether it's access control or device monitoring, secure VPNs or internal firewalls, we ensure that your proprietary information remains secure."
    },
    {
        "question": "Do you sign NDAs with clients and developers?",
        "answer": "Yes. We sign Non-Disclosure Agreements (NDAs) with our clients, the developers, and the entire dedicated team assigned to your project. These NDAs legally bind our team to maintain confidentiality and ensure that all your business data and IP are protected throughout the engagement."
    },
    {
        "question": "Can I host the code and data in my repositories?",
        "answer": "Absolutely. In fact, we recommend that all code, data, and project assets be hosted in your repositories and servers. Your Team in India supports development using your tools and platforms (e.g., GitHub, Bitbucket, GitLab, Azure DevOps, etc.). We ensure you retain 100% control over your IP and deployment pipelines."
    },
    {
        "question": "Do you follow Agile or Scrum methodologies?",
        "answer": "Yes. We primarily follow Agile and Scrum-based methodologies for most of our client projects. Our developers are trained in iterative development, which is particularly evident in daily standups and sprint planning. From backlog grooming to retrospectives, the offshore team remains fully aligned with your product roadmap and delivery cycles."
    },
    {
        "question": "What happens if a developer is unavailable or resigns?",
        "answer": "In the rare case of unavailability or resignation, we proactively initiate a replacement process to ensure zero disruption. Your Team in India maintains a strong talent pipeline. We typically provide a replacement within 1–2 weeks, depending on the complexity of the role. We also facilitate smooth handover and shadowing to maintain project continuity."
    },
    {
        "question": "Where are your offices located?",
        "answer": "Your Team in India is headquartered in Mohali (Chandigarh), India. It is strategically located in one of India's most prominent technology and outsourcing hubs."
    },
    {
        "question": "Do you have a presence in the USA or Europe?",
        "answer": "Yes. While our delivery center is based in India, we maintain client-facing representatives in the USA. It helps us to simplify onboarding, coordination, and consultation. It even helps us to foster time-zone-aligned support and local communication channels for better accessibility."
    },
    {
        "question": "Why is India a preferred destination for software outsourcing?",
        "answer": "India is one of the most trusted global outsourcing hubs due to its vast pool of skilled developers. Besides, it is a location that delivers cost-effective services and strong English communication skills. India has over 5 million tech professionals and a mature IT ecosystem. Above all, India offers high-quality development at a fraction of Western costs, without compromising on time zone coverage or scalability."
    },
    {
        "question": "What are the benefits of working with Your Team in India?",
        "answer": "Vetted, full-time developers across 50+ technologies. Rapid team setup within 7–10 days. Flexible hiring models: hourly, part-time, full-time. End-to-end support (HR, legal, IT, infra). Transparent pricing and zero recruitment fees. Direct control plus a local feel with global delivery excellence. Above all, we bring you a no-questions-asked resource replacement policy."
    },
    {
        "question": "How much cost savings can I expect?",
        "answer": "Clients typically experience cost savings of up to 50–70% by outsourcing to Your Team in India. These savings stem from reduced developer salaries and minimal overhead costs. Additionally, we do not incur any recruitment expenses and have a well-defined operational management structure that consistently prioritizes quality and accountability."
    },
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
        print(e, file=sys.stderr)
        sys.exit(1)

    items = data.get("items") or []
    kb = None
    for k in items:
        if (k.get("name") or "").strip() == "Your Team In India":
            kb = k
            break

    if not kb:
        print('Error: No knowledge base named "Your Team In India" found.', file=sys.stderr)
        print("Available knowledge bases:", [k.get("name") for k in items], file=sys.stderr)
        sys.exit(1)

    kb_id = kb["id"]
    print(f'Found knowledge base: "{kb["name"]}" (id={kb_id})')
    print(f"Adding FAQ source with {len(FAQ_ENTRIES)} Q&A pairs...")

    try:
        result = api_post(
            f"/bases/{kb_id}/sources/faq",
            {"name": "Your Team In India – FAQs (from yourteaminindia.com/faq)", "entries": FAQ_ENTRIES},
        )
        print("Success!")
        print(f"  Source id: {result.get('id')}")
        print(f"  Chunks: {result.get('chunk_count', 0)}")
        print(f"  Status: {result.get('status')}")
    except urllib.error.HTTPError as e:
        body = e.read().decode() if e.fp else ""
        print(f"API error {e.code}: {body}", file=sys.stderr)
        sys.exit(1)
    except urllib.error.URLError as e:
        print(f"Error: {e}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
