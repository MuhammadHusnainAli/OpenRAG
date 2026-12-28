"""Checks around the model: what goes in, what documents contain, what comes out.

These sit on top of the architectural controls (server-bound scope, read-only tools,
row-level security). Pattern checks catch the common cases, not a determined attacker;
the controls underneath are what keeps data apart.
"""
