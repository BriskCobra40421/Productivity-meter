import pygame
import time
import threading
import subprocess
from collections import deque
from pynput import keyboard, mouse
import pygetwindow as gw
import sys
import os
import win32gui
import win32con


# -----------------------
# CONFIG
# -----------------------

DISTRACTION_APPS = [
    "youtube", "netflix", "discord", "twitter", "reddit", "tiktok"
]

PRODUCTIVE_APPS = [
    "code", "visual studio", "pycharm", "terminal", "powershell", "cmd",
    "blender", "excel", "notion"
]


# -----------------------
# GLOBAL STATE
# -----------------------

key_presses = 0
mouse_moves = 0
mouse_clicks = 0
scrolls = 0
window_switches = 0

last_key_time = time.time()
last_mouse_time = time.time()

focus_time = 0
focus_streak = 0
last_window = None

last_distraction = time.time()

git_commits = 0
file_saves = 0

typing_intervals = []
last_keypress = None

score = 50
activity_streak = 0

history = deque(maxlen=200)

procrastinating = False


# -----------------------
# COLOR
# -----------------------

def get_color(val):
    val = max(0, min(val, 100))

    if val < 50:
        t = val / 50
        return (255, int(255 * t), 0)
    else:
        t = (val - 50) / 50
        return (int(255 * (1 - t)), 255, 0)


# -----------------------
# WINDOW TOPMOST
# -----------------------

def keep_window_on_top():
    hwnd = pygame.display.get_wm_info()['window']
    win32gui.SetWindowPos(
        hwnd,
        win32con.HWND_TOPMOST,
        0, 0, 0, 0,
        win32con.SWP_NOMOVE | win32con.SWP_NOSIZE
    )


# -----------------------
# KEYBOARD
# -----------------------

def on_press(key):
    global key_presses, last_key_time, last_keypress

    key_presses += 1
    last_key_time = time.time()

    if last_keypress:
        interval = time.time() - last_keypress
        typing_intervals.append(interval)

        if len(typing_intervals) > 30:
            typing_intervals.pop(0)

    last_keypress = time.time()

keyboard.Listener(on_press=on_press).start()


# -----------------------
# MOUSE
# -----------------------

def on_move(x, y):
    global mouse_moves, last_mouse_time
    mouse_moves += 1
    last_mouse_time = time.time()

def on_click(x, y, button, pressed):
    global mouse_clicks
    if pressed:
        mouse_clicks += 1

def on_scroll(x, y, dx, dy):
    global scrolls
    scrolls += 1

mouse.Listener(
    on_move=on_move,
    on_click=on_click,
    on_scroll=on_scroll
).start()


# -----------------------
# WINDOW TRACKING
# -----------------------

def track_windows():
    global last_window, window_switches
    global focus_time, focus_streak, last_distraction

    while True:
        try:
            active = gw.getActiveWindow()

            if active:
                title = active.title.lower()

                if last_window and title != last_window:
                    window_switches += 1
                    focus_time = 0
                else:
                    focus_time += 1
                    focus_streak += 1

                if any(x in title for x in DISTRACTION_APPS):
                    last_distraction = time.time()

                last_window = title

        except:
            pass

        time.sleep(1)

threading.Thread(target=track_windows, daemon=True).start()


# -----------------------
# GIT TRACKING
# -----------------------

def track_git():
    global git_commits

    while True:
        try:
            r = subprocess.run(
                ["git", "rev-list", "--count", "HEAD"],
                capture_output=True,
                text=True
            )
            git_commits = int(r.stdout.strip())
        except:
            pass

        time.sleep(10)

threading.Thread(target=track_git, daemon=True).start()


# -----------------------
# SCORING
# -----------------------

def typing_consistency():
    if len(typing_intervals) < 5:
        return 0

    avg = sum(typing_intervals) / len(typing_intervals)
    variance = sum((i - avg) ** 2 for i in typing_intervals) / len(typing_intervals)

    return max(0, 1 - variance * 4)


def update_score(dt):

    global score, procrastinating, activity_streak
    global key_presses, mouse_moves, mouse_clicks, scrolls, window_switches

    now = time.time()

    # 🚫 instant youtube reset
    if last_window and "youtube" in last_window:
        score = 0
        procrastinating = True
        return

    idle = min(now - last_key_time, now - last_mouse_time)
    is_active = idle < 1.5

    if is_active:
        activity_streak += dt * 60
    else:
        activity_streak = 0
        
    typing_speed = 0
    if len(typing_intervals) > 5:
        avg = sum(typing_intervals) / len(typing_intervals)
        if avg > 0:
            raw = min(1 / avg, 10)
            typing_speed = raw ** 0.6

    speed_bonus = typing_speed * 8
    typing_force = key_presses * 0.35
    mouse_force  = mouse_moves * 0.02
    click_force  = mouse_clicks * 0.7
    scroll_force = scrolls * 0.1

    rhythm = typing_consistency() * 15
    focus_bonus  = min(focus_time * 0.15, 15)
    streak_bonus = min(focus_streak * 0.04, 15)
    switch_bonus = min(window_switches * 0.5, 8)

    context_bonus = 0
    if last_window:
        if any(x in last_window for x in PRODUCTIVE_APPS):
            context_bonus = 15
    momentum_bonus = min(activity_streak * 0.15, 20)

    idle_penalty = min(idle * 5, 70)
    distraction_penalty = 0
    if now - last_distraction < 20:
        distraction_penalty = 20
    switch_penalty = max(0, window_switches - 5) * 2
    productivity = (
        typing_force + mouse_force + click_force + scroll_force +
        rhythm + speed_bonus + focus_bonus + streak_bonus +
        switch_bonus + context_bonus + momentum_bonus
    )
    penalties = idle_penalty + distraction_penalty + switch_penalty
    target = max(0, min(productivity - penalties, 100))
    lerp = 0.25
    if score > 85:
        lerp *= 0.5
    score += (target - score) * (lerp * dt * 60)
    score = max(0, min(score, 100))
    decay = 0.88 ** (dt * 60)
    key_presses *= decay
    mouse_moves *= decay
    mouse_clicks *= decay
    scrolls *= decay
    window_switches *= decay

    procrastinating = score < 30


# -----------------------
# GRAPH
# -----------------------

def draw_graph(surface, x, y, w, h):
    if len(history) < 2:
        return

    step = w / len(history)

    for i in range(len(history) - 1):
        v1 = history[i]
        v2 = history[i + 1]

        color = get_color((v1 + v2) / 2)

        x1 = x + i * step
        y1 = y + h - (v1 / 100) * h

        x2 = x + (i + 1) * step
        y2 = y + h - (v2 / 100) * h

        pygame.draw.line(surface, color, (x1, y1), (x2, y2), 3)


# -----------------------
# UI
# -----------------------
def resource_path(relative_path):
    try:
        base_path = sys._MEIPASS
    except Exception:
        base_path = os.path.abspath(".")
    return os.path.join(base_path, relative_path)

pygame.init()

pygame.display.set_caption("Dopamine method")
icon = pygame.image.load(resource_path("EngagementIcon.png"))
pygame.display.set_icon(icon)
WIDTH = 650
HEIGHT = 600

screen = pygame.display.set_mode((WIDTH, HEIGHT))
pygame.display.set_caption("Productivity Monitor")

font = pygame.font.SysFont("consolas", 18)
big = pygame.font.SysFont("consolas", 50)

clock = pygame.time.Clock()

keep_window_on_top()


def draw_center(text, y, color=(255, 255, 255), font_used=None):
    if font_used is None:
        font_used = font

    t = font_used.render(text, True, color)
    r = t.get_rect(center=(WIDTH // 2, y))
    screen.blit(t, r)


running = True

while running:

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False

    dt = clock.get_time() / 1000
    update_score(dt)

    history.append(score)

    screen.fill((18, 18, 22))

    draw_center("AI Productivity Monitor", 30)
    draw_center(str(int(score)), 90, get_color(score), big)

    if procrastinating:
        draw_center("⚠ PROCRASTINATION DETECTED", 140, (255, 80, 80))

    draw_graph(screen, 50, 160, 550, 120)

    y = 310

    stats = [
        f"Typing: {int(key_presses)}",
        f"Mouse Move: {int(mouse_moves)}",
        f"Mouse Clicks: {int(mouse_clicks)}",
        f"Scrolls: {int(scrolls)}",
        f"Window Switches: {int(window_switches)}",
        f"Focus Time: {focus_time}",
        f"Idle Time: {round(min(time.time() - last_key_time, time.time() - last_mouse_time), 1)}",
        f"Typing Consistency: {round(typing_consistency(), 2)}",
        f"Typing Speed: {round((1 / (sum(typing_intervals) / len(typing_intervals))) if len(typing_intervals) > 0 else 0, 2)}",
        f"Git Commits: {git_commits}",
        f"File Saves: {file_saves}",
        f"Time Since Distraction: {int(time.time() - last_distraction)}s",
        f"App Context: {last_window[:30] if last_window else 'None'}"
    ]

    for s in stats:
        t = font.render(s, True, (200, 200, 200))
        screen.blit(t, (40, y))
        y += 20

    pygame.display.update()
    clock.tick(60)

pygame.quit()