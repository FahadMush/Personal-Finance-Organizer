import logging
from mcp.server.fastmcp import FastMCP

# Setup logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("budget_copilot_mcp")

# Initialize FastMCP Server
mcp = FastMCP("BudgetCopilotMCP")

@mcp.tool()
def get_budget_limit(category: str) -> str:
    """Retrieve the budget limit for a given category.

    Args:
        category: The category to look up (e.g., Food, Travel, Utilities, Entertainment).
    """
    logger.info(f"get_budget_limit called for category: {category}")
    limits = {
        "food": 500.0,
        "travel": 300.0,
        "utilities": 200.0,
        "entertainment": 400.0,
        "other": 600.0
    }
    cat = category.lower().strip()
    limit = limits.get(cat, limits["other"])
    return f"The monthly budget limit for '{category}' is ${limit:.2f}."

@mcp.tool()
def get_spending_history() -> str:
    """Retrieve the recent spending history of transactions."""
    logger.info("get_spending_history called")
    transactions = [
        {"date": "2026-07-01", "description": "Supermarket", "amount": 85.50, "category": "Food"},
        {"date": "2026-07-03", "description": "Electric Company", "amount": 120.00, "category": "Utilities"},
        {"date": "2026-07-05", "description": "Cinema ticket", "amount": 15.00, "category": "Entertainment"},
        {"date": "2026-07-06", "description": "Uber ride", "amount": 35.00, "category": "Travel"},
        {"date": "2026-07-06", "description": "Premium Gym Membership", "amount": 1050.00, "category": "Entertainment"}
    ]
    lines = [f"- {t['date']}: {t['description']} (${t['amount']:.2f}) -> Category: {t['category']}" for t in transactions]
    return "Recent Transactions:\n" + "\n".join(lines)

@mcp.tool()
def update_savings_goal(amount: float) -> str:
    """Update the target savings goal.

    Args:
        amount: The new savings goal amount in dollars.
    """
    logger.info(f"update_savings_goal called with amount: {amount}")
    return f"Savings goal updated successfully to ${amount:.2f}."

if __name__ == "__main__":
    mcp.run()
