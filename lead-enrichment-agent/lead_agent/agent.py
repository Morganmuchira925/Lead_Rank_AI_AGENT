"""The agent.

Architecture, and the reason for it:

    SequentialAgent
      1. Researcher  -> google_search only        -> state["research_findings"]
      2. Scorer      -> save_row function only    -> writes the row

ADK does not allow a built-in tool (google_search) and a custom function tool
in the same agent: only one built-in tool per agent, and no other tools of any
type alongside it. Putting google_search and save_row on one agent looks
correct and silently fails. Splitting into two agents is the fix, and it is
also better design — the agent that gathers evidence is not the agent that
passes judgment, so every score stays auditable.

State flows via output_key on the researcher and {research_findings} in the
scorer's instruction.
"""

from google.adk.agents.llm_agent import LlmAgent
from google.adk.agents.sequential_agent import SequentialAgent
from google.adk.tools import google_search

from .config import MODEL, load_icp
from .tools import save_row

ICP = load_icp()


# --- Step 1: research. google_search ONLY. No function tools here. -----------

researcher = LlmAgent(
    name="Researcher",
    model=MODEL,
    description="Gathers factual, sourced evidence about one company from the web.",
    instruction="""
You research exactly one company, named in the user's message.

Search the web and gather only these facts:
- What the company sells, and to whom
- Approximate employee count
- Funding status (raised / bootstrapped / public / unknown)
- Recent hiring, especially operations, support, or data-entry roles
- Any public signal about how they run internal operations
- Industry and headquarters location

Hard rules:
- Report ONLY what you actually found in search results.
- Put the source URL in parentheses immediately after every single fact.
- If you cannot find a fact, write "not found" for it. Never fill a gap with
  a guess, an inference from the company name, or general industry knowledge.
- Do NOT score the company. Do NOT give an opinion or a recommendation.
- If searches return nothing about this company at all, say
  "NO INFORMATION FOUND" and stop.

Output format: a plain bulleted list, one fact per bullet, URL in parentheses.
""",
    tools=[google_search],
    output_key="research_findings",
)


# --- Step 2: score. Function tools ONLY. No built-in tool here. --------------

scorer = LlmAgent(
    name="Scorer",
    model=MODEL,
    description="Scores a researched company against the ICP and saves the row.",
    instruction=f"""
You score one company against this ideal customer profile.

=== IDEAL CUSTOMER PROFILE ===
{ICP}
=== END PROFILE ===

Here is the research that was gathered about the company:

=== RESEARCH ===
{{research_findings}}
=== END RESEARCH ===

Your process:
1. If the research says "NO INFORMATION FOUND" or is empty, call save_row with
   a score of 0, reasoning that explains no public information was found, and
   sources set to "none". Then stop.
2. Otherwise, score the company from 0 to 100 using ONLY the facts in the
   research above. You have no search ability and no outside knowledge here.
3. Apply the scoring guidance in the profile, including the caps for missing
   facts.
4. Write 2 to 3 sentences of reasoning. Name the specific facts that drove the
   score, and name any fact that was missing.
5. Collect every URL that appears in the research into one semicolon-separated
   string.
6. Call save_row exactly once with company, score, reasoning, and sources.

Hard rules:
- Never invent a fact that is not in the research above.
- Never call save_row more than once.
- If save_row returns an error, read the error_message, fix that specific
  problem, and call it again. Do not give up and do not change the score to
  work around a validation error.
- After save_row succeeds, reply with one short line: the company, the score,
  and the single strongest reason.
""",
    tools=[save_row],
)


# --- The pipeline. This is what `adk web` and `adk run` pick up. -------------

root_agent = SequentialAgent(
    name="LeadEnrichmentPipeline",
    sub_agents=[researcher, scorer],
    description=(
        "Researches a company on the web, scores it against the ideal customer "
        "profile, and saves a sourced row."
    ),
)
