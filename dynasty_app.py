import csv
import requests
from collections import defaultdict
import re

# -------------------------
# Config
# -------------------------
USER_NAME = "deeto"
LEAGUE_ID = "1198349876597891072"
CSV_FILE = "dynasty_rankings.csv"

# -------------------------
# Load FantasyPros CSV
# -------------------------
def load_fp_csv(file_path):
    rankings = {}
    with open(file_path, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            try:
                overall = int(row['RK'].strip())
            except:
                continue

            name = row['PLAYER NAME'].strip()
            pos_raw = row['POS'].strip()  # ex: WR1, RB15, QB7

            # Split POS into main pos + pos rank
            m = re.match(r"([A-Z]+)(\d+)", pos_raw)
            if m:
                pos = m.group(1)       # WR
                pos_rank = int(m.group(2))  # 1
            else:
                pos = pos_raw
                pos_rank = 9999

            key = normalize(name)
            rankings[key] = {
                "overall": overall,
                "pos": pos,
                "pos_rank": pos_rank
            }

    return rankings

# -------------------------
# Normalize names for matching
# -------------------------
def normalize(name):
    """
    Normalize player names for matching.
    - Lowercase
    - Remove punctuation
    - Remove common suffixes (Jr, Sr, II, III, IV, V)
    - Remove extra spaces
    """
    name = name.lower()
    # Remove punctuation
    name = re.sub(r"[.'-]", " ", name)
    # Remove suffixes like jr, sr, ii, iii, iv, v (word boundaries)
    name = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", name)
    # Clean up multiple spaces
    name = " ".join(name.split())
    return name

# -------------------------
# Sleeper API helpers
# -------------------------
def get_user_id(username):
    r = requests.get(f"https://api.sleeper.app/v1/user/{username}")
    r.raise_for_status()
    return r.json()["user_id"]

def get_rosters(league_id):
    r = requests.get(f"https://api.sleeper.app/v1/league/{league_id}/rosters")
    r.raise_for_status()
    return r.json()

def get_all_players():
    r = requests.get("https://api.sleeper.app/v1/players/nfl")
    r.raise_for_status()
    return r.json()

# -------------------------
# Get player info
# -------------------------
def get_player_info(pid, players, rankings):
    p = players.get(pid, {})
    name = p.get("full_name", f"Unknown {pid}")
    pos = p.get("position", "?")
    key = normalize(name)

    if key in rankings:
        info = rankings[key]
        return name, pos, info["overall"], info["pos"], info["pos_rank"]

    return name, pos, 9999, pos, 9999  # fallback

# -------------------------
# Main
# -------------------------
def main():
    print("Loading FantasyPros rankings CSV...")
    fp_rankings = load_fp_csv(CSV_FILE)

    print("Fetching Sleeper data...")
    user_id = get_user_id(USER_NAME)
    players = get_all_players()
    rosters = get_rosters(LEAGUE_ID)
    my_team = next(r for r in rosters if r["owner_id"] == user_id)

    starters = [pid for pid in my_team["starters"] if pid != "0"]
    bench = set(my_team["players"]) - set(starters)
    ir = set(my_team.get("reserve", []))
    taxi = set(my_team.get("taxi", []))

    slot_order = ["QB", "RB", "RB", "WR", "WR", "WR", "TE", "WRT", "WRT", "WRTQ"]

    starter_list = []
    for slot, pid in zip(slot_order, starters):
        name, sleeper_pos, overall, csv_pos, csv_pos_rank = get_player_info(pid, players, fp_rankings)
        starter_list.append((slot, name, sleeper_pos, overall, csv_pos, csv_pos_rank))

    # -------------------------
    # Group ALL players by position (avoid duplicates)
    # -------------------------
    position_groups = defaultdict(list)
    added_players = set()  # track normalized names to prevent duplicates

    # Starters
    for slot, name, sleeper_pos, overall, csv_pos, csv_pos_rank in starter_list:
        key = normalize(name)
        if key not in added_players:
            position_groups[csv_pos].append((name, overall, csv_pos, csv_pos_rank))
            added_players.add(key)

    # Bench
    for pid in bench:
        name, sleeper_pos, overall, csv_pos, csv_pos_rank = get_player_info(pid, players, fp_rankings)
        key = normalize(name)
        if key not in added_players:
            position_groups[csv_pos].append((name, overall, csv_pos, csv_pos_rank))
            added_players.add(key)

    # IR
    for pid in ir:
        name, sleeper_pos, overall, csv_pos, csv_pos_rank = get_player_info(pid, players, fp_rankings)
        key = normalize(name)
        if key not in added_players:
            position_groups[csv_pos].append((name, overall, csv_pos, csv_pos_rank))
            added_players.add(key)

    # Taxi
    for pid in taxi:
        name, sleeper_pos, overall, csv_pos, csv_pos_rank = get_player_info(pid, players, fp_rankings)
        key = normalize(name)
        if key not in added_players:
            position_groups[csv_pos].append((name, overall, csv_pos, csv_pos_rank))
            added_players.add(key)

    # Sort by fantasypros overall rank
    for pos in position_groups:
        position_groups[pos].sort(key=lambda x: x[1])

    # -------------------------
    # OUTPUT
    # -------------------------
    print("\n====================")
    print("BY POSITION (Clean Format)")
    print("====================")

    top_rb_count = 2
    top_wr_count = 3
    top_te_count = 1

    # Track top players per position to exclude for Flex
    top_rb = position_groups["RB"][:top_rb_count] if "RB" in position_groups else []
    top_wr = position_groups["WR"][:top_wr_count] if "WR" in position_groups else []
    top_te = position_groups["TE"][:top_te_count] if "TE" in position_groups else []

    # Current output
    for pos in ["QB", "RB", "WR", "TE"]:
        if pos not in position_groups:
            continue

        print(f"\n--- {pos} ---")
        counter = 1

        for name, overall, csv_pos, csv_pos_rank in position_groups[pos]:
            print(f"{pos}{counter} {name} {csv_pos}{csv_pos_rank} #{overall}")
            counter += 1

    # -------------------------
    # FLEX OUTPUT
    # -------------------------
    flex_candidates = []

    # Combine RB, WR, TE excluding the top starters
    if "RB" in position_groups:
        flex_candidates.extend(position_groups["RB"][top_rb_count:])
    if "WR" in position_groups:
        flex_candidates.extend(position_groups["WR"][top_wr_count:])
    if "TE" in position_groups:
        flex_candidates.extend(position_groups["TE"][top_te_count:])

    # Sort by overall rank
    flex_candidates.sort(key=lambda x: x[1])

    print("\n--- FLEX ---")
    flex_counter = 1
    for name, overall, csv_pos, csv_pos_rank in flex_candidates:
        print(f"FLEX{flex_counter} {name} {csv_pos}{csv_pos_rank} #{overall}")
        flex_counter += 1

    # -------------------------
    # DEPTH CHART VISUALIZATION
    # -------------------------
    print("\n====================")
    print("DEPTH CHART")
    print("====================")
    print(f"{'Position':<8} {'Starter':<25} {'Flex Eligible'}")
    print("-" * 60)

    # Starter slots
    slots = [
        ("QB", position_groups.get("QB", [])),
        ("RB", position_groups.get("RB", [])[:top_rb_count]),
        ("WR", position_groups.get("WR", [])[:top_wr_count]),
        ("TE", position_groups.get("TE", [])[:top_te_count])
    ]

    # FLEX candidates by position
    flex_dict = defaultdict(list)
    for name, overall, csv_pos, csv_pos_rank in flex_candidates:
        flex_dict[csv_pos].append(f"{name} #{overall}")

    # Print depth chart rows
    for pos, starters in slots:
        for idx, (name, overall, csv_pos, csv_pos_rank) in enumerate(starters, start=1):
            starter_slot = f"{pos}{idx}" if pos != "QB" else pos
            flex_display = ", ".join(flex_dict[pos])
            print(f"{starter_slot:<8} {name} #{overall:<22} {flex_display}")

    print("\nDone.")

if __name__ == "__main__":
    main()
