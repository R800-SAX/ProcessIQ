import io

import matplotlib
import networkx as nx
import numpy as np

matplotlib.use("Agg")
import matplotlib.pyplot as plt

NAVY = "#172033"
INDIGO = "#3454D1"
MUTED = "#64748B"
BORDER = "#E2E8F0"
GREEN = "#15803D"
AMBER = "#B45309"
RED = "#B91C1C"


def _apply_style(ax, title: str, xlabel: str = "", ylabel: str = "") -> None:
    ax.set_facecolor("#FFFFFF")
    ax.spines["top"].set_visible(False)
    ax.spines["right"].set_visible(False)
    ax.spines["left"].set_color(BORDER)
    ax.spines["bottom"].set_color(BORDER)
    ax.tick_params(colors=NAVY, labelsize=8.5)
    ax.set_title(title, fontsize=10.5, fontweight="bold", color=NAVY, pad=10, loc="left")
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=8.5, color=MUTED)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=8.5, color=MUTED)
    ax.grid(axis="y", linestyle="--", alpha=0.4, color=BORDER)


def _fig_to_buf(fig) -> io.BytesIO:
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=220, bbox_inches="tight", facecolor="#FFFFFF")
    plt.close(fig)
    buf.seek(0)
    return buf


def render_dfg_diagram(graph: dict, bottlenecks: dict) -> io.BytesIO | None:
    """Render high-resolution Directly-Follows Graph with highlighted bottlenecks."""
    nodes = graph.get("nodes", [])
    edges = graph.get("edges", [])
    if not nodes:
        return None

    G = nx.DiGraph()
    for n in nodes[:18]:
        G.add_node(n["id"], count=n["count"])

    top_bn = {
        (b["source"], b["target"]) for b in (bottlenecks or {}).get("items", [])[:2]
    }
    valid_nodes = set(G.nodes())
    for e in edges:
        if e["source"] in valid_nodes and e["target"] in valid_nodes:
            G.add_edge(
                e["source"],
                e["target"],
                count=e["count"],
                hours=e["median_gap_seconds"] / 3600.0,
                is_bn=(e["source"], e["target"]) in top_bn,
            )

    fig, ax = plt.subplots(figsize=(8.2, 4.6))
    ax.set_facecolor("#FFFFFF")
    ax.axis("off")

    try:
        pos = nx.kamada_kawai_layout(G)
    except (ImportError, RuntimeError, ValueError):
        pos = nx.spring_layout(G, seed=42, k=1.4)

    node_labels = {n: f"{n}\n({G.nodes[n]['count']})" for n in G.nodes()}
    nx.draw_networkx_nodes(
        G,
        pos,
        ax=ax,
        node_size=1900,
        node_color="#F7F8FA",
        edgecolors=INDIGO,
        linewidths=1.8,
        node_shape="s",
    )
    nx.draw_networkx_labels(
        G, pos, labels=node_labels, ax=ax, font_size=7.5, font_color=NAVY, font_weight="bold"
    )

    normal_edges = [(u, v) for u, v, d in G.edges(data=True) if not d.get("is_bn")]
    bn_edges = [(u, v) for u, v, d in G.edges(data=True) if d.get("is_bn")]

    if normal_edges:
        nx.draw_networkx_edges(
            G,
            pos,
            edgelist=normal_edges,
            ax=ax,
            edge_color="#94A3B8",
            arrows=True,
            arrowsize=14,
            connectionstyle="arc3,rad=0.12",
            width=1.4,
        )
    if bn_edges:
        nx.draw_networkx_edges(
            G,
            pos,
            edgelist=bn_edges,
            ax=ax,
            edge_color=RED,
            arrows=True,
            arrowsize=16,
            connectionstyle="arc3,rad=0.12",
            width=2.4,
        )

    edge_labels = {
        (u, v): f"{d['count']} ({d['hours']:.1f}h)" for u, v, d in G.edges(data=True)
    }
    nx.draw_networkx_edge_labels(
        G, pos, edge_labels=edge_labels, ax=ax, font_size=6.8, font_color=NAVY
    )
    ax.set_title(
        "Directly-Follows Process Graph (Red = Top Bottleneck Transitions)",
        fontsize=10.5,
        fontweight="bold",
        color=NAVY,
        loc="left",
        pad=8,
    )
    return _fig_to_buf(fig)


def render_activity_frequency_chart(performance: dict) -> io.BytesIO | None:
    acts = (performance or {}).get("activities", [])[:12]
    if not acts:
        return None
    fig, ax = plt.subplots(figsize=(6.8, 3.2))
    labels = [a["activity"] for a in acts][::-1]
    vals = [a["event_count"] for a in acts][::-1]
    ax.barh(labels, vals, color=INDIGO, height=0.6)
    _apply_style(ax, "Activity Frequency Distribution", xlabel="Event Count")
    ax.grid(axis="x", linestyle="--", alpha=0.4, color=BORDER)
    ax.grid(axis="y", visible=False)
    return _fig_to_buf(fig)


def render_throughput_chart(kpis: dict) -> io.BytesIO | None:
    trends = (kpis or {}).get("trends", [])
    if not trends:
        return None
    fig, ax = plt.subplots(figsize=(6.8, 3.0))
    dates = [t["date"] for t in trends]
    started = [t["started_cases"] for t in trends]
    completed = [t["completed_cases"] for t in trends]
    ax.plot(dates, started, color=INDIGO, linewidth=1.8, label="Started Cases")
    ax.plot(dates, completed, color=GREEN, linewidth=1.8, label="Completed Cases")
    step = max(len(dates) // 8, 1)
    ax.set_xticks(range(0, len(dates), step))
    ax.set_xticklabels([dates[i] for i in range(0, len(dates), step)], rotation=25, ha="right")
    _apply_style(ax, "Daily Case Throughput", ylabel="Cases")
    ax.legend(frameon=False, fontsize=8)
    return _fig_to_buf(fig)


def render_cycle_histogram(kpis: dict) -> io.BytesIO | None:
    hist = (kpis or {}).get("cycle_time_histogram", {})
    labels = hist.get("labels", [])
    counts = hist.get("counts", [])
    if not labels:
        return None
    fig, ax = plt.subplots(figsize=(6.8, 3.0))
    ax.bar(range(len(labels)), counts, color=MUTED, width=0.75)
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=30, ha="right", fontsize=7.5)
    _apply_style(ax, hist.get("metric_label", "Cycle Time Distribution"), ylabel="Cases")
    return _fig_to_buf(fig)


def render_sla_donut(kpis: dict) -> io.BytesIO | None:
    sla = (kpis or {}).get("sla_breakdown", {})
    if not sla.get("available"):
        return None
    vals = [sla.get("within_sla", 0), sla.get("breached", 0), sla.get("ongoing_overdue", 0)]
    labels = ["Within SLA", "Breached", "Ongoing Overdue"]
    colors = [GREEN, RED, AMBER]
    filtered = [(v, l, c) for v, l, c in zip(vals, labels, colors) if v > 0]
    if not filtered:
        return None
    fig, ax = plt.subplots(figsize=(4.6, 3.2))
    ax.pie(
        [x[0] for x in filtered],
        labels=[f"{x[1]} ({x[0]})" for x in filtered],
        colors=[x[2] for x in filtered],
        autopct="%1.1f%%",
        startangle=90,
        wedgeprops={"width": 0.45, "edgecolor": "#FFFFFF"},
        textprops={"fontsize": 8, "color": NAVY},
    )
    ax.set_title("SLA Compliance Breakdown", fontsize=10.5, fontweight="bold", color=NAVY)
    return _fig_to_buf(fig)


def render_resource_workload_chart(performance: dict) -> io.BytesIO | None:
    res = (performance or {}).get("resources", [])[:12]
    if not res:
        return None
    fig, ax = plt.subplots(figsize=(6.8, 3.2))
    labels = [r["resource"] for r in res][::-1]
    vals = [r["event_count"] for r in res][::-1]
    ax.barh(labels, vals, color="#475569", height=0.6)
    _apply_style(ax, "Resource Workload (Assigned Events)", xlabel="Event Count")
    ax.grid(axis="x", linestyle="--", alpha=0.4, color=BORDER)
    ax.grid(axis="y", visible=False)
    return _fig_to_buf(fig)


def render_bottleneck_chart(bottlenecks: dict) -> io.BytesIO | None:
    items = (bottlenecks or {}).get("items", [])[:10]
    if not items:
        return None
    fig, ax = plt.subplots(figsize=(6.8, 3.4))
    labels = [b["transition"] for b in items][::-1]
    med = [b["median_gap_seconds"] / 3600.0 for b in items][::-1]
    p90 = [b["p90_gap_seconds"] / 3600.0 for b in items][::-1]
    y = np.arange(len(labels))
    ax.barh(y - 0.18, med, height=0.35, color=INDIGO, label="Median Gap (h)")
    ax.barh(y + 0.18, p90, height=0.35, color=AMBER, label="P90 Gap (h)")
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=7.5)
    _apply_style(ax, "Top Transition Durations (Hours)", xlabel="Inter-Event Time (Hours)")
    ax.grid(axis="x", linestyle="--", alpha=0.4, color=BORDER)
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, fontsize=8)
    return _fig_to_buf(fig)


def render_variants_chart(variants: dict) -> io.BytesIO | None:
    items = (variants or {}).get("items", [])[:10]
    if not items:
        return None
    fig, ax = plt.subplots(figsize=(6.8, 3.0))
    labels = [f"V{v['rank']}" for v in items]
    counts = [v["case_count"] for v in items]
    cum = [v["cumulative_coverage"] * 100.0 for v in items]
    ax.bar(labels, counts, color=INDIGO, label="Cases")
    ax2 = ax.twinx()
    ax2.plot(labels, cum, color=GREEN, marker="o", linewidth=1.6, label="Cumulative %")
    ax2.set_ylim(0, 105)
    ax2.set_ylabel("Cumulative Coverage (%)", fontsize=8, color=GREEN)
    _apply_style(ax, "Top 10 Process Variants", ylabel="Case Count")
    return _fig_to_buf(fig)


def render_anomaly_chart(anom_payload: dict) -> io.BytesIO | None:
    hist = (anom_payload or {}).get("score_histogram", {})
    labels = hist.get("labels", [])
    counts = hist.get("counts", [])
    if not labels:
        return None
    fig, ax = plt.subplots(figsize=(6.8, 2.9))
    ax.bar(range(len(labels)), counts, color=RED, alpha=0.8, width=0.75)
    ax.set_xticks(range(len(labels)))
    ax.set_xticklabels(labels, rotation=30, ha="right", fontsize=7.5)
    _apply_style(ax, "IsolationForest Anomaly Score Distribution", ylabel="Cases")
    return _fig_to_buf(fig)


def render_actual_vs_predicted_chart(avp: list[dict]) -> io.BytesIO | None:
    if not avp:
        return None
    fig, ax = plt.subplots(figsize=(5.5, 3.2))
    actual = [p["actual_hours"] for p in avp]
    pred = [p["predicted_hours"] for p in avp]
    ax.scatter(actual, pred, color=INDIGO, alpha=0.6, s=16)
    max_v = max(max(actual, default=1), max(pred, default=1))
    ax.plot([0, max_v], [0, max_v], color=MUTED, linestyle="--", linewidth=1.2, label="Ideal y=x")
    _apply_style(ax, "Remaining Time: Actual vs. Predicted", xlabel="Actual (h)", ylabel="Predicted (h)")
    ax.legend(frameon=False, fontsize=8)
    return _fig_to_buf(fig)


def render_simulation_chart(sim_result: dict) -> io.BytesIO | None:
    if not sim_result:
        return None
    base = sim_result.get("baseline", {})
    scen = sim_result.get("scenario", {})
    fig, ax = plt.subplots(figsize=(5.8, 3.0))
    metrics = ["Mean Cycle Time (h)", "Mean Wait Time (h)"]
    x = np.arange(len(metrics))
    ax.bar(x - 0.18, [base.get("cycle_hours_mean", 0), base.get("wait_hours_mean", 0)], width=0.35, color=MUTED, label="Baseline")
    ax.bar(x + 0.18, [scen.get("cycle_hours_mean", 0), scen.get("wait_hours_mean", 0)], width=0.35, color=INDIGO, label="Scenario")
    ax.set_xticks(x)
    ax.set_xticklabels(metrics)
    _apply_style(ax, "Simulation: Baseline vs. Scenario", ylabel="Hours")
    ax.legend(frameon=False, fontsize=8)
    return _fig_to_buf(fig)
