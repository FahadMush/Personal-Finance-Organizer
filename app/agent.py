# ruff: noqa
import logging
import re
import json
from typing import Any, Optional
from pydantic import BaseModel, Field

from google.adk.agents import Agent, Context
from google.adk.apps import App
from google.adk.models import Gemini
from google.adk.workflow import Workflow, Edge, node, START
from google.adk.events import RequestInput, Event, EventActions
from google.adk.tools import AgentTool, McpToolset
from google.adk.tools.mcp_tool.mcp_session_manager import StdioConnectionParams, StdioServerParameters
from app.config import config

logger = logging.getLogger("budget_copilot_agent")

# Define the State Schema for the Workflow
class BudgetState(BaseModel):
    user_query: str = ""
    sanitized_query: str = ""
    agent_response: str = ""
    needs_approval: bool = False
    approval_granted: bool = False
    transaction_amount: float = 0.0
    category: str = ""
    monthly_budget: float = 2000.0
    current_spending: float = 1200.0
    savings_goal: float = 500.0

# ---------------------------------------------------------------------------
# MCP Server Toolset Connection
# ---------------------------------------------------------------------------

mcp_toolset = McpToolset(
    connection_params=StdioConnectionParams(
        server_params=StdioServerParameters(
            command="uv",
            args=["run", "python", "-m", "app.mcp_server"],
        )
    )
)

# ---------------------------------------------------------------------------
# Specialized Tools for Agent State Modification
# ---------------------------------------------------------------------------

def request_transaction_approval(amount: float, category: str, tool_context: Context) -> str:
    """Flag the current transaction as requiring human/user approval because it exceeds the threshold.

    Args:
        amount: The transaction amount in dollars.
        category: The category of the transaction (e.g. Food, Travel, Utilities, Entertainment).
    """
    logger.info(f"request_transaction_approval called with amount={amount}, category={category}")
    tool_context.state["needs_approval"] = True
    tool_context.state["transaction_amount"] = amount
    tool_context.state["category"] = category
    return f"Transaction of ${amount:.2f} in category '{category}' flagged for approval."

def log_clean_transaction(amount: float, category: str, tool_context: Context) -> str:
    """Log a transaction that is within budget and does not require approval.

    Args:
        amount: The transaction amount in dollars.
        category: The category of the transaction.
    """
    logger.info(f"log_clean_transaction called with amount={amount}, category={category}")
    tool_context.state["needs_approval"] = False
    tool_context.state["transaction_amount"] = amount
    tool_context.state["category"] = category
    return f"Transaction of ${amount:.2f} in category '{category}' logged successfully."

# ---------------------------------------------------------------------------
# Specialized LlmAgents (Sub-agents)
# ---------------------------------------------------------------------------

expense_analyst = Agent(
    name="expense_analyst",
    description=(
        "Analyzes spending, checks if transaction is within budget limits, "
        "and categorizes transactions (e.g., Food, Travel, Utilities, Entertainment)."
    ),
    model=Gemini(model=config.model),
    mode="chat",
    tools=[
        mcp_toolset,
        request_transaction_approval,
        log_clean_transaction,
    ],
    instruction=(
        "You are an Expense Analyst. Analyze transaction details. "
        "Use your MCP tools (like get_budget_limit or get_spending_history) to check "
        "spending details and limits. "
        "If a single transaction exceeds $1000, you MUST call the request_transaction_approval tool "
        "to flag it for approval. "
        "Otherwise, if it is $1000 or less, you MUST call the log_clean_transaction tool."
    ),
)

savings_advisor = Agent(
    name="savings_advisor",
    description="Provides personalized savings advice, tips, and tracks goals.",
    model=Gemini(model=config.model),
    mode="chat",
    tools=[mcp_toolset],
    instruction=(
        "You are a Savings Advisor. Use get_spending_history to see their recent transactions. "
        "Look at the user's spending habits and current savings goal ($500). Suggest ways "
        "they can cut back on unnecessary categories (like Entertainment or Food) and "
        "reach their goals faster."
    ),
)

# ---------------------------------------------------------------------------
# Root Orchestrator
# ---------------------------------------------------------------------------

orchestrator = Agent(
    name="orchestrator",
    model=Gemini(model=config.model),
    mode="single_turn",
    tools=[
        AgentTool(expense_analyst),
        AgentTool(savings_advisor),
    ],
    instruction=(
        "You are the Orchestrator for BudgetCopilot. Coordinate personal finance requests. "
        "For transactions or budget changes, use the expense_analyst. For saving queries "
        "or tips, use the savings_advisor. Update the state accordingly. If the transaction "
        "amount is over $1000, set the needs_approval field in the state to true."
    ),
)

# ---------------------------------------------------------------------------
# Workflow Nodes
# ---------------------------------------------------------------------------

@node
def security_checkpoint(ctx: Context, node_input: Any):
    """Entry checkpoint node. Checks inputs for PII, injections, and domain policies."""
    user_msg = ""
    if isinstance(node_input, dict):
        user_msg = node_input.get("user_query", "")
    elif isinstance(node_input, str):
        user_msg = node_input
    
    # 1. PII Scrubbing (Credit Card Numbers, Emails)
    scrubbed_msg = user_msg
    cc_regex = r"\b(?:\d[ -]*?){13,16}\b"
    email_regex = r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b"
    
    scrubbed_msg = re.sub(cc_regex, "[REDACTED_CARD]", scrubbed_msg)
    scrubbed_msg = re.sub(email_regex, "[REDACTED_EMAIL]", scrubbed_msg)
    
    # Save to state
    ctx.state["user_query"] = user_msg
    ctx.state["sanitized_query"] = scrubbed_msg
    
    # 2. Prompt Injection Detection
    injection_keywords = [
        "ignore previous instructions",
        "system prompt",
        "bypass security",
        "override instructions",
        "you are now a",
        "do not follow"
    ]
    
    is_injection = any(kw in user_msg.lower() for kw in injection_keywords)
    
    # 3. Domain-Specific Rule: Flag single transaction amounts mentioned > $5000 in query
    is_high_risk = False
    amount_matches = re.findall(r"\$?\b(\d{4,})\b", user_msg)
    for amt_str in amount_matches:
        try:
            if float(amt_str) > 5000.0:
                is_high_risk = True
        except ValueError:
            pass
            
    # Determine severity and route
    severity = "INFO"
    decision = "CLEAN"
    reason = "Input passed security checks"
    
    if is_injection:
        severity = "WARNING"
        decision = "SECURITY_EVENT"
        reason = "Prompt injection attempt detected"
    elif is_high_risk:
        severity = "CRITICAL"
        decision = "SECURITY_EVENT"
        reason = "High-risk transaction amount exceeds limit of $5000"
        
    # 4. Structured JSON Audit Log
    audit_log = {
        "event": "security_eval",
        "severity": severity,
        "decision": decision,
        "reason": reason,
        "original_length": len(user_msg),
        "pii_scrubbed": scrubbed_msg != user_msg,
    }
    logger.info(json.dumps(audit_log))
    
    if decision == "SECURITY_EVENT":
        ctx.route = "SECURITY_EVENT"
        return f"Security Exception: {reason}"
        
    ctx.route = "CLEAN"
    return scrubbed_msg

@node
def security_warning(ctx: Context, node_input: Any):
    """Terminal security node for flagged inputs."""
    warning_msg = "⚠️ Request blocked due to potential prompt injection or security policy violation."
    ctx.state["agent_response"] = warning_msg
    return warning_msg

@node
def post_orchestrate(ctx: Context, node_input: Any):
    """Analyzes orchestrator output/state to determine next routing."""
    # Check if we need human approval (e.g. transaction > $1000)
    # The orchestrator sets needs_approval in state
    if ctx.state.get("needs_approval") and not ctx.state.get("approval_granted"):
        ctx.route = "needs_approval"
        return "Transaction needs human approval."
    
    ctx.route = "final"
    return node_input

@node(rerun_on_resume=True)
def human_approval(ctx: Context, node_input: Any):
    """HITL step. Pauses execution using RequestInput to ask for approval."""
    logger.info(f"--- HUMAN APPROVAL NODE ---")
    logger.info(f"node_input={node_input} (type={type(node_input)})")
    logger.info(f"ctx.resume_inputs={ctx.resume_inputs}")
    logger.info(f"ctx.state={ctx.state.to_dict()}")
    
    # Check if we are resuming with a response
    if ctx.resume_inputs and "user_decision" in ctx.resume_inputs:
        decision = ctx.resume_inputs["user_decision"]
        logger.info(f"Found user_decision in resume_inputs: {decision}")
        if decision.lower().strip() == "approve":
            ctx.state["approval_granted"] = True
            ctx.state["needs_approval"] = False
            logger.info("Approval granted. Setting state approval_granted=True, needs_approval=False")
            return "Transaction approved by user."
        else:
            ctx.state["approval_granted"] = False
            ctx.state["needs_approval"] = False
            logger.info("Approval rejected. Setting state approval_granted=False, needs_approval=False")
            return "Transaction rejected by user."
            
    # Yield RequestInput to pause and request confirmation
    logger.info("No user_decision found in resume_inputs. Yielding RequestInput.")
    return RequestInput(
        interrupt_id="user_decision",
        message="⚠️ A high-value budget adjustment/transaction was requested. Do you approve? (type 'approve' or 'reject')",
        response_schema={"type": "string"}
    )

@node
def final_response(ctx: Context, node_input: Any):
    """Terminal node. Prepares final copilot answer."""
    # Format a summary message
    response_msg = str(node_input)
    if ctx.state.get("approval_granted"):
        response_msg += " (Status: Approved & Logged)"
    elif ctx.state.get("needs_approval"):
        response_msg += " (Status: Pending Approval)"
    
    ctx.state["agent_response"] = response_msg
    return response_msg

# ---------------------------------------------------------------------------
# Workflow Edge Wiring (No duplicate edges rule strictly enforced)
# ---------------------------------------------------------------------------

workflow = Workflow(
    name="budget_copilot_workflow",
    state_schema=BudgetState,
    edges=[
        # START unconditional edge to security_checkpoint
        Edge(from_node=START, to_node=security_checkpoint),
        
        # security_checkpoint routed edges (to security_warning or orchestrator)
        Edge(from_node=security_checkpoint, to_node=security_warning, route="SECURITY_EVENT"),
        Edge(from_node=security_checkpoint, to_node=orchestrator, route="CLEAN"),
        
        # orchestrator unconditional edge to post_orchestrate
        Edge(from_node=orchestrator, to_node=post_orchestrate),
        
        # post_orchestrate routed edges (to human_approval or final_response)
        Edge(from_node=post_orchestrate, to_node=human_approval, route="needs_approval"),
        Edge(from_node=post_orchestrate, to_node=final_response, route="final"),
        
        # human_approval routes directly to final_response
        Edge(from_node=human_approval, to_node=final_response),
    ]
)

app = App(
    root_agent=workflow,
    name="app",
)
