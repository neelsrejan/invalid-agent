"""Names the Jira client needs without importing the chart code."""

SPRINT_NAME = "INV investigation"
POINTS_PROPERTY = "inv-points"


def points_label(points: int) -> str:
    """Visible fallback when the Story Points field is not on the screen.

    Jira labels reject a colon, so the label is points-N. The same count is
    also stored as the issue property inv-points.
    """
    return f"points-{int(points)}"
