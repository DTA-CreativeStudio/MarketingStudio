from pathlib import Path
import re

guide = Path("prompts/DTA_All_Development_Prompts.md").read_text(encoding="utf8")
rows = re.findall(r"^# (B\d+) . (.*)\n+\*\*.*?Requires (.*?) . (FR.*)$", guide, re.M)
assert len(rows) == 51
out = ["# Ordered backlog", ""] + [
    f"- {i} {t} (requires {dep})" for i, t, dep, fr in rows
]
out += ["", "ID | Component | Owner | Prompt | Acceptance", "---|---|---|---|---"]
for n, (i, test) in enumerate(
    zip(
        [4, 9, 13, 17, 15, 16, 13, 10, 22, 28, 22, 8, 5, 32, 34, 30, 35, 4, 38],
        "deny_foreign_scope validate_import save_brief compare_concepts compile_version route_provider exercise_nine_modes reload_layers check_dimensions open_formats inspect_export enforce_rights enforce_quorum verify_destination reconcile_metrics detect_defect require_consent reject_revoked enforce_seats".split(),
    ),
    1,
):
    out.append(
        f"FR{n:02} | {rows[i - 1][1]} | Engineering | B{i:02} | {test.replace('_', ' ')}"
    )
# Keep confidential answers out of this public engineering map.
groups = [
    (10, 12, "Strategy lead"),
    (17, 18, "Editorial lead"),
    (20, 14, "Research lead"),
    (25, 12, "Campaign lead"),
    (26, 31, "Review lead"),
    (27, 40, "Finance"),
    (28, 5, "Workspace owner"),
    (29, 34, "Analyst"),
    (36, 9, "Brand owner"),
    (37, 8, "Asset steward"),
    (40, 10, "Designer"),
    (46, 20, "Design lead"),
    (48, 23, "Designer"),
    (54, 21, "Art director"),
    (59, 25, "Motion lead"),
    (62, 26, "Motion lead"),
    (63, 1, "Architect"),
    (64, 48, "Operations"),
    (65, 16, "Platform"),
    (66, 19, "Designer"),
    (67, 5, "Workspace owner"),
    (68, 13, "Producer"),
    (69, 28, "Producer"),
    (70, 8, "Asset steward"),
    (71, 4, "Identity"),
    (72, 31, "Review lead"),
    (73, 32, "Publisher"),
    (74, 34, "Analyst"),
    (75, 22, "Renderer"),
    (76, 20, "Design lead"),
    (77, 30, "Quality"),
    (78, 17, "Platform"),
    (79, 2, "Platform"),
    (80, 49, "Release lead"),
    (81, 38, "Finance"),
    (82, 47, "Security"),
    (83, 15, "Editorial lead"),
    (84, 1, "Architect"),
    (85, 13, "Producer"),
    (86, 17, "Creative lead"),
    (87, 16, "Platform"),
    (91, 30, "Quality"),
    (92, 35, "Analyst"),
    (93, 8, "Asset steward"),
    (94, 33, "Publisher"),
]
for i in range(1, 95):
    _, prompt, owner = next(g for g in groups if i <= g[0])
    out.append(
        f"D{i:02} | {rows[prompt - 1][1]} | {owner} | B09 to B{prompt:02} | test_inputs.Inputs.test_round_trip ID {i}, retain topic, answer and status"
    )
Path("docs/build/traceability.md").write_text("\n".join(out) + "\n", encoding="utf8")
