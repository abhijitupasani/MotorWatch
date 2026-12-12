"""The virtual motor. Both screens share one copy of it."""
import random
import threading
import time
from collections import deque
from datetime import datetime

FAULTS = {
    "phase": "Single phasing (B phase lost)",
    "overload": "Overload",
    "low_voltage": "Low voltage",
    "fan": "Cooling fan blocked",
}

# Slow faults: name -> (label, daily growth)
SLOW = {
    "vibration": ("Bearing wearing out", 0.012),
    "temp": ("Cooling path slowly clogging", 0.20),
    "imbalance": ("Terminal slowly loosening", 0.008),
}
SPEEDS = {"Off": 0, "Slow": 1, "Fast": 2.5}


class Motor:
    def __init__(self):
        self.lock = threading.Lock()
        self.reset()

    def reset(self):
        self.on = True
        self.load = 85
        self.faults = {key: False for key in FAULTS}
        self.temp = 90.0
        self.slow = {name: "Off" for name in SLOW}
        self.level = {name: 0.0 for name in SLOW}
        self.timelapse = True  # 1 second = 1 day for slow faults
        self.days = deque(maxlen=365)  # one summary per running day
        self.history = deque(maxlen=120)
        self.alerts = deque(maxlen=30)
        self.active = set()
        self.last = time.time()
        self.run_seconds = 1250 * 3600  # example starting run hours
        for _ in range(45):  # example healthy history
            self._record_day()
        self._step()

    def _record_day(self):
        """Grow the slow faults by one day and store that day's average."""
        for name, (_, growth) in SLOW.items():
            speed = SPEEDS[self.slow[name]]
            if speed:  # damage speeds up as it gets worse
                self.level[name] += growth * speed * (1 + self.level[name] / (30 * growth * 4))
        self.level["vibration"] = min(self.level["vibration"], 5)
        self.level["temp"] = min(self.level["temp"], 70)
        self.level["imbalance"] = min(self.level["imbalance"], 4)
        self.days.append({
            "vibration": 0.9 + self.level["vibration"] + random.gauss(0, 0.04),
            "temp": 90 + self.level["temp"] + random.gauss(0, 0.7),
            "imbalance": abs(0.15 + self.level["imbalance"] + random.gauss(0, 0.05)),
        })

    def skip_days(self, count=10):
        with self.lock:
            if self.on:
                for _ in range(count):
                    self._record_day()
                self.run_seconds += count * 24 * 3600
                self.temp = max(self.temp, 90 + self.level["temp"])
            self._step()

    def update(self):
        """Move the simulation forward by one step for each second passed."""
        with self.lock:
            steps = int(time.time() - self.last)
            if steps:
                self.last += steps
                for _ in range(min(steps, 120)):
                    if self.timelapse and self.on:
                        self._record_day()
                        self.run_seconds += 24 * 3600
                    self._step()

    def _step(self):
        f = self.faults
        load = max(self.load / 100, 1.3) if f["overload"] else self.load / 100
        voltage = (360 if f["low_voltage"] else 415) + random.uniform(-2, 2)
        amps = 14.5 * load * 415 / voltage
        phases = [1.73, 1.73, 0] if f["phase"] else [1, 1, 1]
        current = [amps * k + random.uniform(-0.15, 0.15) if self.on and k else 0.0
                   for k in phases]

        # Heating grows with the square of the current
        heat = 70 * (max(current) / 14.5) ** 2 * (1.7 if f["fan"] else 1)
        if current[0]:
            current[0] += self.level["imbalance"]
        heat += self.level["temp"]
        self.temp += (40 + heat - self.temp) * (0.1 if self.on else 0.04)

        vibration = 0.0
        if self.on:
            vibration = 0.9 + self.level["vibration"] + (2.2 if f["phase"] else 0) + random.uniform(-0.05, 0.05)

        self.reading = {"R": current[0], "Y": current[1], "B": current[2],
                        "voltage": voltage, "temp": self.temp, "vibration": vibration}
        if self.on:
            self.run_seconds += 1
        self.history.append(self.reading)
        self._check()

    def _check(self):
        r = self.reading
        rules = {
            "Phase lost: check fuses and contactor": self.on and self.faults["phase"],
            "Overcurrent: check the load": max(r["R"], r["Y"], r["B"]) > 15.5,
            "Low voltage: check the supply": r["voltage"] < 374,
            "Winding hot: check cooling and load": r["temp"] > 120,
            "High vibration: check bearings and alignment": r["vibration"] > 1.8,
        }
        for message, is_bad in rules.items():
            if is_bad and message not in self.active:
                self.active.add(message)
                self.alerts.appendleft((datetime.now().strftime("%H:%M:%S"), message))
            elif not is_bad:
                self.active.discard(message)
