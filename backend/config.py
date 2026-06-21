"""
Central configuration.

Everything that's likely to need tweaking lives here (or is overridable via
environment variables), so you're not hunting through the codebase when
GGG/poe.ninja changes something or a new PoE2 league starts.
"""
import os

# --- League ---------------------------------------------------------------
# PoE2 leagues rotate every ~3-4 months. As of this writing (June 2026) the
# active challenge league is "Runes of Aldur". Check
# https://poe.ninja/poe2/economy/ for the current league name/slug if prices
# stop updating or look stale - that's the #1 likely cause.
LEAGUE_NAME = os.environ.get("POE2_LEAGUE", "Runes of Aldur")

# --- Data source -----------------------------------------------------------
# This is an UNDOCUMENTED poe.ninja endpoint (discovered via browser network
# inspection, not an official/published API). It can change shape or
# disappear without notice. Treat everything downstream of fetch_overview()
# as "best effort" and keep the parsing defensive.
POE_NINJA_BASE_URL = "https://poe.ninja/poe2/api/economy/exchange/current/overview"
OVERVIEW_NAME = "Currency"

# --- poe2scout (non-currency item categories) ------------------------------
# poe.ninja's PoE2 economy API only exposes items tradeable on the in-game
# Currency Exchange (i.e. orbs/shards). Fragments, Soul Cores, Essences,
# Runes, Abyssal Bones, etc. are NOT on the exchange, so they never appear in
# that feed. poe2scout.com is a community site (built on GGG trade-listing
# data) that DOES publish those categories through a clean, documented public
# REST API - including 7-day daily price logs. We use it to fill in every
# category poe.ninja can't.
#
# Prices from poe2scout are denominated in Exalted Orbs. We convert them to
# Divine Orbs (the unit the rest of this app stores) using poe2scout's own
# Divine Orb price each poll, so the existing chart/prediction/formatting code
# works unchanged.
POE2SCOUT_BASE_URL = "https://poe2scout.com/api"
POE2SCOUT_REALM = "poe2"
# poe2scout uses the full league display name in its path, same as poe.ninja's
# LEAGUE_NAME, so we reuse LEAGUE_NAME directly.
# Currency-type category apiId slugs to pull from poe2scout. We deliberately
# skip "currency" (poe.ninja already covers the exchange currencies) and only
# fetch the categories poe.ninja can't serve.
POE2SCOUT_CATEGORIES = [
    "fragments",
    "runes",
    "essences",
    "ultimatum",            # Soul Cores
    "expedition",           # Expedition Coinage & Artifacts
    "ritual",               # Ritual Omens
    "vaultkeys",            # Reliquary Keys
    "breach",
    "abyss",                # Abyssal Bones
    "uncutgems",            # Uncut Gems
    "lineagesupportgems",   # Lineage Support Gems
    "delirium",
    "incursion",
    "idol",                 # Idols
]
POE2SCOUT_PER_PAGE = 250

# --- Politeness / rate limiting --------------------------------------------
# poe.ninja is a free community site, not a paid API. Don't hammer it.
# 5 minutes is plenty of resolution for a "trading dashboard" feel without
# being a bad citizen. If you need faster updates, talk to the poe.ninja
# team about their plans first.
POLL_INTERVAL_SECONDS = int(os.environ.get("POLL_INTERVAL_SECONDS", 300))
HTTP_TIMEOUT_SECONDS = 15
USER_AGENT = "poe2-market-tracker/0.1 (personal project; contact: set-your-email-here)"

# --- Storage ----------------------------------------------------------------
DB_PATH = os.environ.get("POE2_DB_PATH", os.path.join(os.path.dirname(__file__), "poe2_market.db"))
DATABASE_URL = f"sqlite:///{DB_PATH}"

# How long to keep snapshots before pruning (in days). Keep this generous;
# the rows are tiny. Set to 0 to disable pruning.
RETENTION_DAYS = int(os.environ.get("RETENTION_DAYS", 90))
