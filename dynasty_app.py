import csv
import requests
from collections import defaultdict
import re
import streamlit as st

# -------------------------
# Config (can be overridden in sidebar)
# -------------------------
DEFAULT_USER_NAME = "deeto"
DEFAULT_LEAGUE_ID = "1198349876597891072"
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
    name = name.lower()
    name = re.sub(r"[.'-]", " ", name)
    name = re.sub(r"\b(jr|sr|ii|iii|iv|v)\b", "", name)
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
# Build outputs (returns string)
# -------------------------
def generate_output(user_name, league_id):
    output_lines = []

    output_lines.append("Loading FantasyPros rankings CSV...")
    fp_rankings = load_fp_csv(CSV_FILE)

    output_lines.append("Fetching Sleeper data...")
    user_id = get_user_id(user_name)
    players = get_all_players()
    rosters = get_rosters(league_id)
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

    # Group ALL players by position (avoid duplicates)
    position_groups = defaultdict(list)
    added_players = set()

    for slot, name, sleeper_pos, overall, csv_pos, csv_pos_rank in starter_list:
        key = normalize(name)
        if key not in added_players:
            position_groups[csv_pos].append((name, overall, csv_pos, csv_pos_rank))
            added_players.add(key)

    for group, pid_list in [("Bench", bench), ("IR", ir), ("Taxi", taxi)]:
        for pid in pid_list:
            name, sleeper_pos, overall, csv_pos, csv_pos_rank = get_player_info(pid, players, fp_rankings)
            key = normalize(name)
            if key not in added_players:
                position_groups[csv_pos].append((name, overall, csv_pos, csv_pos_rank))
                added_players.add(key)

    # Sort by overall rank
    for pos in position_groups:
        position_groups[pos].sort(key=lambda x: x[1])

    # -------------------------
    # BY POSITION (Clean Format)
    # -------------------------
    output_lines.append("\n====================")
    output_lines.append("BY POSITION (Clean Format)")
    output_lines.append("====================")

    top_rb_count = 2
    top_wr_count = 3
    top_te_count = 1

    top_rb = position_groups["RB"][:top_rb_count] if "RB" in position_groups else []
    top_wr = position_groups["WR"][:top_wr_count] if "WR" in position_groups else []
    top_te = position_groups["TE"][:top_te_count] if "TE" in position_groups else []

    for pos in ["QB", "RB", "WR", "TE"]:
        if pos not in position_groups:
            continue
        output_lines.append(f"\n--- {pos} ---")
        counter = 1
        for name, overall, csv_pos, csv_pos_rank in position_groups[pos]:
            output_lines.append(f"{pos}{counter} {name} {csv_pos}{csv_pos_rank} #{overall}")
            counter += 1

    # -------------------------
    # FLEX OUTPUT
    # -------------------------
    flex_candidates = []
    if "RB" in position_groups:
        flex_candidates.extend(position_groups["RB"][top_rb_count:])
    if "WR" in position_groups:
        flex_candidates.extend(position_groups["WR"][top_wr_count:])
    if "TE" in position_groups:
        flex_candidates.extend(position_groups["TE"][top_te_count:])

    flex_candidates.sort(key=lambda x: x[1])

    output_lines.append("\n--- FLEX ---")
    flex_counter = 1
    for name, overall, csv_pos, csv_pos_rank in flex_candidates:
        output_lines.append(f"FLEX{flex_counter} {name} {csv_pos}{csv_pos_rank} #{overall}")
        flex_counter += 1

    # -------------------------
    # DEPTH CHART VISUALIZATION
    # -------------------------
    output_lines.append("\n====================")
    output_lines.append("DEPTH CHART")
    output_lines.append("====================")
    output_lines.append(f"{'Position':<8} {'Starter':<25} {'Flex Eligible'}")
    output_lines.append("-" * 60)

    slots = [
        ("QB", position_groups.get("QB", [])),
        ("RB", position_groups.get("RB", [])[:top_rb_count]),
        ("WR", position_groups.get("WR", [])[:top_wr_count]),
        ("TE", position_groups.get("TE", [])[:top_te_count])
    ]

    flex_dict = defaultdict(list)
    for name, overall, csv_pos, csv_pos_rank in flex_candidates:
        flex_dict[csv_pos].append(f"{name} #{overall}")

    for pos, starters in slots:
        for idx, (name, overall, csv_pos, csv_pos_rank) in enumerate(starters, start=1):
            starter_slot = f"{pos}{idx}" if pos != "QB" else pos
            flex_display = ", ".join(flex_dict[pos])
            output_lines.append(f"{starter_slot:<8} {name} #{overall:<22} {flex_display}")

    return "\n".join(output_lines)

# -------------------------
# Streamlit App
# -------------------------
def main():
    st.title("Dynasty Fantasy Lineup Viewer")

    # Sidebar inputs
    user_name = st.sidebar.text_input("Sleeper Username", DEFAULT_USER_NAME)
    league_id = st.sidebar.text_input("League ID", DEFAULT_LEAGUE_ID)

    if st.sidebar.button("Load Team"):
        with st.spinner("Fetching data..."):
            try:
                output_text = generate_output(user_name, league_id)
                st.code(output_text)
            except Exception as e:
                st.error(f"Error: {e}")

if __name__ == "__main__":
    main()
