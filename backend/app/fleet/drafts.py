"""Proposal drafts for the Writer agent (and POST /api/fleet/draft)."""
from .. import assistant, llm, repo


async def write_proposal(user: dict, *, job_id: str, title: str, description: str, url: str, platform: str,
                         match_score: int, skills: str, tone: str, instructions: str) -> dict:
    """The Writer agent's proposal: Job Radar's draft plus the agent's own rules. Saved to "proposals", so Job
    Radar lists it too. Returns {proposal, proposalId, aiGenerated}."""
    rules = instructions.strip()
    system = (
        "You write winning freelance proposals. 120-160 words, first person, "
        f"{tone} tone. Open with a specific hook about THIS job, show relevant "
        "experience, give a concrete 2-3 step plan, end with one question. "
        "No greetings like 'Dear', no placeholders, no invented facts about the freelancer, plain text."
    )
    if rules:
        system += f"\nThe freelancer's own rules for every proposal (follow them unless they conflict with honesty):\n{rules}"
    generated = await llm.achat(
        [
            {"role": "system", "content": system},
            {"role": "user", "content": (
                f"Freelancer skills: {assistant.redact_for_draft(skills) or 'not specified'}.\n"
                f"Job title: {assistant.redact_for_draft(title)}\nPlatform: {platform or 'unknown'}\n"
                f"Job description: {assistant.redact_for_draft(description)[:1500]}\n\nWrite the proposal to submit."
            )},
        ],
        max_tokens=500,
    )
    text = (generated or "").strip() or _template_proposal(title, skills)
    saved = await repo.add("proposals", user["id"], {
        "jobId": job_id, "jobTitle": title, "jobUrl": url,
        "platform": platform, "matchScore": match_score, "body": text,
        "status": "draft", "aiGenerated": bool(generated), "source": "Agent Fleet",
    })
    return {"proposal": text, "proposalId": saved["id"], "aiGenerated": bool(generated)}


def _template_proposal(title: str, skills: str) -> str:
    return (
        f"Hi, your posting for \"{title}\" lines up closely with my work in {skills or 'this kind of work'}. "
        "I've delivered similar projects recently and can start right away. "
        "My plan: (1) a quick call to confirm scope and success criteria, (2) a working first version fast, "
        "(3) revisions until you're happy. What's your ideal timeline?"
    )
