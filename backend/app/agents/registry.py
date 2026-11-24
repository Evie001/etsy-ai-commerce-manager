"""The fourteen agents and their boundaries.

An agent here is a named responsibility with typed inputs and outputs, not a free-running chatbot. Agents exchange rows
and Pydantic models; none receives another's prose as instructions, and none has tools that act on the outside world.
"""
from dataclasses import dataclass


@dataclass(frozen=True)
class Agent:
    key: str
    name: str
    does: str
    engine: str  # deterministic | ai | both
    tier: str
    module: str
    reads: str
    writes: str
    cannot: str


AGENTS = [
    Agent("market_research", "Market Research", "Imports and normalises authorised market data", "both", "standard",
          "services.research", "CSV, Etsy search totals, manual entries", "observations", "Invent or interpolate numbers"),
    Agent("competitor_analysis", "Competitor Analysis", "Aggregate competition and price facts; review themes", "both", "standard",
          "services.research / services.tasks", "Etsy search totals, reviews you supply", "observations, review insights",
          "Store or copy competitor listings"),
    Agent("product_discovery", "Product Discovery", "Turns evidence into ranked ideas", "both", "complex", "services.opportunities",
          "observations, preferences", "opportunities", "Bypass mandatory filters"),
    Agent("profitability", "Profitability", "Fees, margins, break-even, scenarios", "deterministic", "-", "services.finance",
          "fee rules, FX, costs", "economics", "Use AI"),
    Agent("design_generation", "Design Generation", "Prompts, images, typography, print checks", "both", "image", "services.studio",
          "approved products", "design versions", "Approve its own work"),
    Agent("mockup_generation", "Mockup Generation", "Illustrations, guides, template composites", "deterministic", "-", "services.imaging",
          "approved designs", "product images", "Label renders as photos"),
    Agent("seo", "SEO", "Listing copy and quality scoring", "both", "standard", "services.listings", "recorded product facts",
          "listing drafts", "State facts not on record"),
    Agent("compliance", "Compliance", "Policy, IP and field rules; optional AI second look", "both", "standard", "services.compliance",
          "everything about a product", "compliance reports", "Grant legal clearance or clear a rule finding"),
    Agent("supplier_management", "Supplier Management", "Catalogue, comparison, product setup", "deterministic", "-",
          "services.suppliers", "supplier APIs", "supplier offers", "Order without authorisation"),
    Agent("listing_management", "Listing Management", "Etsy drafts, publishing, price changes", "deterministic", "-",
          "services.etsy.publishing", "approved listings", "Etsy drafts", "Publish without a person's approval"),
    Agent("order_management", "Order Management", "Validation, fulfilment, tracking", "deterministic", "-", "services.orders",
          "Etsy receipts", "fulfilments", "Exceed spend limits or order twice"),
    Agent("customer_service", "Customer Service", "Reply drafts from recorded facts", "both", "light", "services.engagement",
          "cases, orders, policies", "drafts", "Send messages or promise refunds"),
    Agent("marketing", "Marketing", "Campaign content and calendar", "both", "standard", "services.engagement", "products, campaigns",
          "content drafts", "Post anything"),
    Agent("business_intelligence", "Business Intelligence", "Recommendations with evidence", "both", "complex", "services.analyst",
          "ledger, orders, stats", "recommendations", "Change prices, listings or ad spend"),
]
