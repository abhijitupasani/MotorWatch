"""Two screens: the motor end and the panel dashboard."""
from datetime import datetime

import pandas as pd
import plotly.graph_objects as go
import streamlit as st

from analytics import health_score, is_unusual
from forecast import CHECKS, forecast
from motor import FAULTS, SLOW, SPEEDS, Motor

st.set_page_config(page_title="Motor Watch", layout="wide", initial_sidebar_state="collapsed")

GREEN, AMBER, RED, CYAN, MUTED = "#34d399", "#fbbf24", "#f87171", "#22d3ee", "#8ea0bd"
PHASE = {"R": "#f87171", "Y": "#fbbf24", "B": "#60a5fa"}

st.markdown("""
<style>
.block-container {padding: 1rem 1.5rem; max-width: 100%;}
header[data-testid="stHeader"] {display: none;}
.bar {display:flex; justify-content:space-between; align-items:center; flex-wrap:wrap; gap:12px;
      background:linear-gradient(90deg,#13233d,#0f1a2c); border:1px solid #24344f; border-radius:12px; padding:12px 20px;}
.brand {font-size:24px; font-weight:700; letter-spacing:1px;}
.sub {color:#8ea0bd; font-size:13px;}
.pill {border:1px solid; border-radius:30px; padding:6px 18px; font-weight:700;}
.pill i {display:inline-block; width:10px; height:10px; border-radius:50%; background:currentColor;
         margin-right:8px; box-shadow:0 0 10px currentColor;}
.cards {display:grid; grid-template-columns:repeat(auto-fit,minmax(150px,1fr)); gap:12px;}
.card {background:#121d30; border:1px solid #24344f; border-radius:12px; padding:10px 16px;}
.card span {color:#8ea0bd; font-size:12px; text-transform:uppercase; letter-spacing:1px;}
.card b {display:block; font-size:30px; line-height:1.3;}
.card small {color:#8ea0bd;}
.row {display:flex; justify-content:space-between; gap:10px; border-bottom:1px solid #24344f; padding:7px 0;}
</style>
""", unsafe_allow_html=True)


if "motor_instance" not in st.session_state:
    st.session_state["motor_instance"] = Motor()
motor = st.session_state["motor_instance"]


# ---------- Screen 1: motor end ----------
def set_value(name):
    setattr(motor, name, st.session_state[name])


def set_fault(key):
    motor.faults[key] = st.session_state[key]


def set_slow(name):
    motor.slow[name] = st.session_state[f"slow_{name}"]


@st.fragment(run_every=1)
def motor_screen():
    motor.update()
    st.title("Motor end")
    st.caption("Pump 3 · 7.5 kW · 415 V · 14.5 A")

    # Keep controls in sync with this session's motor.
    st.session_state.on = motor.on
    st.session_state.load = motor.load
    for key in FAULTS:
        st.session_state[key] = motor.faults[key]

    left, right = st.columns(2)
    with left.container(border=True):
        st.subheader("Run")
        st.toggle("Motor running", key="on", on_change=set_value, args=("on",))
        st.slider("Load (%)", 20, 120, key="load", on_change=set_value, args=("load",))
        st.button("Reset motor", on_click=motor.reset)
    with right.container(border=True):
        st.subheader("Sudden faults")
        for key, label in FAULTS.items():
            st.toggle(label, key=key, on_change=set_fault, args=(key,))

    with st.container(border=True):
        st.subheader("Slow faults (build up over days)")
        for col, (name, (label, _)) in zip(st.columns(3), SLOW.items()):
            st.session_state[f"slow_{name}"] = motor.slow[name]
            col.select_slider(label, list(SPEEDS), key=f"slow_{name}", on_change=set_slow, args=(name,))
        st.session_state.timelapse = motor.timelapse
        st.toggle("Time-lapse: 1 second = 1 day", key="timelapse", on_change=set_value, args=("timelapse",))
        st.button("Skip 10 days", on_click=motor.skip_days)


# ---------- Screen 2: panel dashboard ----------
def card(label, value, note="", colour="#e6edf7"):
    return f'<div class="card"><span>{label}</span><b style="color:{colour}">{value}</b><small>{note}</small></div>'


def style(fig, height, title):
    fig.update_layout(height=height, paper_bgcolor="#121d30", plot_bgcolor="#121d30",
                      font_color="#e6edf7", margin=dict(l=36, r=22, t=44, b=14),
                      title=dict(text=title, font_size=14, x=0.04),
                      uirevision="motor-watch",
                      transition=dict(duration=500, easing="cubic-in-out"))
    return fig


def gauge(title, value, unit, top, limit, colour, bottom=0, low=False):
    """low=True means readings below the limit are the bad ones."""
    fig = go.Figure(go.Indicator(
        mode="gauge+number",
        value=value,
        number={"suffix": f" {unit}", "font": {"size": 26},
                "valueformat": ".0f" if top > 100 else ".1f"},
        gauge={
            "axis": {"range": [bottom, top], "tickfont": {"size": 10}},
            "bar": {"color": colour, "thickness": 0.7},
            "bgcolor": "#0a1220",
            "borderwidth": 0,
            "steps": [{"range": [bottom, limit] if low else [limit, top], "color": "#4a2433"}],
        },
    ))
    return style(fig, 175, title)


def trend(title, data, columns, limit):
    fig = go.Figure()
    for column in columns:
        colour = PHASE.get(column, CYAN)
        fig.add_scatter(y=data[column], name=column, mode="lines",
                        line=dict(color=colour, width=2.5),
                        fill="tozeroy" if len(columns) == 1 else None)
    fig.add_hline(y=limit, line_dash="dash", line_color=RED)
    values = data[columns]
    low = min(values.min().min(), limit)
    high = max(values.max().max(), limit)
    pad = (high - low) * 0.15 + 0.5
    fig.update_yaxes(range=[max(low - pad, 0), high + pad], gridcolor="#24344f")
    fig.update_xaxes(showgrid=False, showticklabels=False)
    fig.update_layout(showlegend=len(columns) > 1, legend=dict(orientation="h", x=1, xanchor="right", y=1.2))
    return style(fig, 230, title)


def span(p):
    """Show the estimate as a range, because it is not exact."""
    if p["latest"] is None:
        return f"{p['days']} days or more"
    if p["latest"] - p["days"] < 3:
        return f"about {p['days']} days"
    return f"{p['days']} to {p['latest']} days"


def deep_panel(results):
    """Slow-trend predictions: what to maintain, and by when."""
    left, right = st.columns([3, 2])
    dated = {n: p for n, p in results.items() if p and p["days"] is not None}
    worst = min(dated, key=lambda n: dated[n]["days"]) if dated else None

    with left.container(border=True, height=300):
        st.markdown("**Deep monitoring: slow-developing faults**")
        if worst:
            p, cause = dated[worst], CHECKS[worst][5]
            headline = ("Failure level reached. Stop and repair." if p["days"] == 0 else
                        f"If it keeps running like this: failure level in {span(p)}. "
                        f"Do maintenance before {p['plan_by']:%d %b %Y}.")
            colour = RED if p["days"] < 15 else AMBER
            st.markdown(f'<div style="color:{colour};font-size:19px;font-weight:700">{headline}</div>'
                        f'<div class="sub">Likely cause: {cause}. Action: {CHECKS[worst][6]}.</div>',
                        unsafe_allow_html=True)
        elif any(results.values()):
            st.markdown("A slow rise has started. No failure expected within a year.")
        else:
            st.markdown(f'<div style="color:{GREEN};font-size:19px;font-weight:700">'
                        'No developing fault found.</div>', unsafe_allow_html=True)
        rows = ""
        for name, p in results.items():
            cause, unit = CHECKS[name][5], CHECKS[name][4]
            if p is None:
                trend_text, left_text = "Stable", "--"
            else:
                trend_text = f"{p['per_week']:+.2f} {unit} per week"
                left_text = "over a year" if p["days"] is None else span(p)
            rows += (f'<div class="row"><span style="flex:2">{cause}</span>'
                     f'<span style="flex:2">{trend_text}</span><b>{left_text}</b></div>')
        st.markdown(rows, unsafe_allow_html=True)

    with right:
        name = worst or next((n for n, p in results.items() if p), "vibration")
        history = [d[name] for d in motor.days][-60:]
        fig = go.Figure()
        fig.add_scatter(x=list(range(1 - len(history), 1)), y=history, name="Measured",
                        line=dict(color=CYAN, width=2.5))
        if results[name]:
            ahead = results[name]["projected"]
            fig.add_scatter(x=list(range(1, len(ahead) + 1)), y=ahead, name="Forecast",
                            line=dict(color=AMBER, width=2.5, dash="dot"))
        fig.add_hline(y=CHECKS[name][2], line_dash="dash", line_color=AMBER, annotation_text="maintain")
        fig.add_hline(y=CHECKS[name][3], line_dash="dash", line_color=RED, annotation_text="failure")
        fig.update_xaxes(gridcolor="#24344f", ticksuffix=" d")
        fig.update_yaxes(gridcolor="#24344f")
        fig.update_layout(legend=dict(orientation="h", x=1, xanchor="right", y=1.15))
        st.plotly_chart(style(fig, 300, f"{CHECKS[name][5]} ({CHECKS[name][4]})"),
                        key="forecast", theme=None, config={"displayModeBar": False})


@st.fragment(run_every=1)
def dashboard_screen():
    motor.update()
    r = motor.reading
    score = health_score(r)
    results = {name: forecast([d[name] for d in motor.days], name) for name in CHECKS}
    amps = (r["R"] + r["Y"] + r["B"]) / 3
    power = 1.732 * r["voltage"] * amps * 0.85 / 1000  # assumes power factor 0.85

    if not motor.on:
        state, colour = "STOPPED", MUTED
    elif motor.faults["phase"] or r["temp"] > 140 or r["vibration"] > 4.5:
        state, colour = "CRITICAL", RED
    elif motor.active:
        state, colour = "WARNING", AMBER
    elif any(results.values()):
        state, colour = "PLAN MAINTENANCE", AMBER
    else:
        state, colour = "HEALTHY", GREEN

    st.markdown(f"""<div class="bar"><div><div class="brand">MOTOR WATCH</div>
        <div class="sub">Pump 3 · 7.5 kW induction motor · Simulated data</div></div>
        <div class="sub">{datetime.now():%d %b %Y · %H:%M:%S}</div>
        <div class="pill" style="color:{colour}"><i></i>{state}</div></div>""", unsafe_allow_html=True)

    score_colour = GREEN if score >= 80 else AMBER if score >= 50 else RED
    st.markdown('<div class="cards">'
                + card("Health score", f"{score}%" if motor.on else "--", "from live readings", score_colour)
                + card("Status", "RUN" if motor.on else "OFF", f"load setting {motor.load}%")
                + card("Input power", f"{power if motor.on else 0:.1f} kW", "estimated")
                + card("Run hours", f"{motor.run_seconds / 3600:,.1f}", "total")
                + card("Active alarms", len(motor.active), "right now", RED if motor.active else GREEN)
                + '</div>', unsafe_allow_html=True)

    deep_panel(results)

    gauges = [
        ("R phase current", r["R"], "A", 30, 15.5, PHASE["R"]),
        ("Y phase current", r["Y"], "A", 30, 15.5, PHASE["Y"]),
        ("B phase current", r["B"], "A", 30, 15.5, PHASE["B"]),
        ("Line voltage", r["voltage"], "V", 450, 374, CYAN),
        ("Winding temp", r["temp"], "°C", 180, 120, CYAN),
        ("Vibration (mm/s)", r["vibration"], "", 6, 1.8, CYAN),
    ]
    for col, (title, value, unit, top, limit, bar) in zip(st.columns(6), gauges):
        voltage = unit == "V"
        col.plotly_chart(gauge(title, value, unit, top, limit, bar, 300 if voltage else 0, voltage),
                         key=title, theme=None, config={"displayModeBar": False})

    data = pd.DataFrame(motor.history)
    charts = [("Phase current (A)", ["R", "Y", "B"], 15.5),
              ("Winding temperature (°C)", ["temp"], 120),
              ("Vibration (mm/s)", ["vibration"], 1.8)]
    for col, (title, columns, limit) in zip(st.columns(3), charts):
        col.plotly_chart(trend(title, data, columns, limit),
                         key=f"trend {title}", theme=None, config={"displayModeBar": False})

    if not motor.on:
        verdict, tone = "Motor stopped, not analysing", MUTED
    elif is_unusual(r, motor.load):
        verdict, tone = "Unusual pattern detected", AMBER
    else:
        verdict, tone = "Matches normal behaviour", GREEN

    with st.container(border=True, height=240):
        st.markdown(f'**Alarm log** &nbsp; · &nbsp; AI anomaly check: <b style="color:{tone}">{verdict}</b>',
                    unsafe_allow_html=True)
        rows = "".join(
            f'<div class="row"><span class="sub">{when}</span><span style="flex:1">{message}</span>'
            f'<b style="color:{RED if message in motor.active else MUTED}">'
            f'{"ACTIVE" if message in motor.active else "CLEARED"}</b></div>'
            for when, message in motor.alerts)
        st.markdown(rows or '<span class="sub">No alarms recorded.</span>', unsafe_allow_html=True)


st.navigation([
    st.Page(motor_screen, title="Motor end", url_path="motor", default=True),
    st.Page(dashboard_screen, title="Panel dashboard", url_path="dashboard"),
], position="hidden").run()
