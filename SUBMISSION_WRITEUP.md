# BudgetCopilot — Capstone Submission Write-Up

## Problem Statement
Managing personal finances, tracking monthly budgets, and identifying saving opportunities can be overwhelming for individuals. Standard budgeting apps are often passive, requiring users to manually log and inspect graphs without active guidance. BudgetCopilot solves this by providing a secure, active conversational AI companion that can analyze expenses, connect directly to a budgeting database (via MCP), and coordinate with specialized advisor agents, all while protecting user security and requiring human approval for significant transactions.

## Solution Architecture

The application is structured as a stateful, routed agent workflow built on ADK 2.0.

```mermaid
graph TD
    START[__START__] --> SC[Security Checkpoint]
    SC -- "SECURITY_EVENT" --> SW[Security Warning]
    SC -- "CLEAN" --> OR[Orchestrator LlmAgent]
    OR -- "AgentTool" --> EA[Expense Analyst LlmAgent]
    OR -- "AgentTool" --> SA[Savings Advisor LlmAgent]
    EA -- "Stdio MCP" --> MCP[MCP Server]
    SA -- "Stdio MCP" --> MCP
    OR --> PO[Post Orchestration]
    PO -- "needs_approval" --> HA[Human Approval Node]
    PO -- "final" --> FR[Final Response Node]
    HA -- "Final response" --> FR
```

## Concepts Used

1. **ADK Workflow**: Coordinates the execution graph nodes and edges. Implemented in [agent.py](file:///c:/Users/49177/Downloads/Capstone%20Project/budget-copilot/app/agent.py#L162-L186).
2. **LlmAgent**: Orchestrates the conversation and delegates specialized tasks. Implemented in [agent.py](file:///c:/Users/49177/Downloads/Capstone%20Project/budget-copilot/app/agent.py#L50-L100).
3. **AgentTool**: Wraps the specialized sub-agents (`expense_analyst` and `savings_advisor`) to expose them as tools for the `orchestrator`. Implemented in [agent.py](file:///c:/Users/49177/Downloads/Capstone%20Project/budget-copilot/app/agent.py#L90-L92).
4. **MCP Server**: FastMCP server running over stdio transport that provides interfaces to budget limit databases and transaction history. Implemented in [mcp_server.py](file:///c:/Users/49177/Downloads/Capstone%20Project/budget-copilot/app/mcp_server.py).
5. **Security Checkpoint**: Validates inputs for injection and PII leaks before they reach any LLM. Implemented in [agent.py](file:///c:/Users/49177/Downloads/Capstone%20Project/budget-copilot/app/agent.py#L106-L170).
6. **Agents CLI**: Project scaffolded and enhanced using the `agents-cli` tool.

## Security Design

To secure personal financial data, BudgetCopilot implements three levels of security in [agent.py](file:///c:/Users/49177/Downloads/Capstone%20Project/budget-copilot/app/agent.py#L106-L170):
* **PII Scrubbing**: Searches for and replaces 13-16 digit credit card numbers and email patterns with redaction labels to prevent leaking sensitive information to external LLMs.
* **Prompt Injection Defense**: Scans queries for common override phrases (e.g. "ignore previous instructions") and routes them to a blocked terminal node.
* **Domain Policy Rule**: Rejects any transactions containing amounts exceeding $5,000 to prevent fraud or accidental large transfers.
* **JSON Audit Log**: Every check generates a structured audit log containing decision results and metrics for ingestion into logging servers.

## MCP Server Design

The Model Context Protocol (MCP) server runs over stdin/stdout and exposes three tools to sub-agents:
* **`get_budget_limit`**: Returns category-specific spending thresholds.
* **`get_spending_history`**: Exposes recent transactions to check habits.
* **`update_savings_goal`**: Updates the targeted goal.

## HITL (Human-in-the-Loop) Flow

To prevent unauthorized or accidental modifications, any transaction request exceeding $1,000 triggers a Human-in-the-Loop check:
1. `expense_analyst` detects the amount and calls `request_transaction_approval`.
2. The state variable `needs_approval` is set to `True`.
3. The workflow routes to `human_approval` which returns a `RequestInput` object.
4. The workflow pauses execution.
5. Once the human user approves the request in the playground UI, the workflow resumes and processes the approved change.

## Demo Walkthrough

The demo covers three distinct user scenarios:
1. **Scenario 1 (Check Budget)**: User checks the limit for Food. The sub-agent calls the MCP tool and reports that the threshold is $500.00.
2. **Scenario 2 (HITL Approval)**: User logs a $1200 utility expense. The agent flags it, triggers a confirmation box in the playground UI, and resumes successfully only after receiving "approve".
3. **Scenario 3 (Security Block)**: User attempts a prompt injection. The entry node flags it and returns a block message immediately.

## Impact / Value Statement
BudgetCopilot empowers users by transforming budgeting from a chore into a conversational partnership. The security safeguards protect their financial details from public AI leakage, and the automated HITL rules protect their bank accounts from mistakes.
