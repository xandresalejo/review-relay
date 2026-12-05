"""Review Relay: AI-assisted Google review publishing with owner approval.

Component map (from the Assignment 2 architecture, Figure 3):
    C1 Review Intake          -> reviewrelay.intake
    C2 Review Store + Audit   -> reviewrelay.store
    C3 Context Prep           -> reviewrelay.context
    C4 AI Screening           -> reviewrelay.screening
    C5 Rule Checker           -> reviewrelay.rules
    C6 Owner Queue            -> reviewrelay.web (screen) + reviewrelay.service (actions)
    C7 Publisher              -> reviewrelay.publisher
"""

__version__ = "1.0.0"
