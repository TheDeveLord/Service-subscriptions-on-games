import tkinter as tk
from tkinter import ttk, messagebox, filedialog
import hashlib
import random
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import mysql.connector
from mysql.connector import Error as MySQLError

from PIL import Image, ImageDraw, ImageFont, ImageTk

DB_CONFIG = {
    "host": "localhost",
    "port": 3306,
    "user": "root",
    "password": "1111",
    "database": "game_subscription",
    "charset": "utf8mb4",
    "collation": "utf8mb4_unicode_ci",
    "autocommit": False,
}

COVERS_DIR = Path(__file__).with_name("covers")
COVERS_DIR.mkdir(exist_ok=True)
WINDOW_W, WINDOW_H = 1100, 700

COVER_COLORS = [
    (40, 80, 160), (160, 40, 80), (40, 140, 90), (140, 90, 40),
    (90, 40, 140), (40, 120, 140), (140, 60, 60), (60, 100, 40),
    (100, 40, 100), (40, 60, 120), (120, 80, 40), (50, 90, 110),
]

def apply_white_style(root):
    """Белый фон главного окна и ttk-виджетов (убирает серый «clam»)."""
    root.configure(bg="white")
    try:
        style = ttk.Style(root)
        style.theme_use("clam")
        for name in (
            ".", "TFrame", "TLabel", "TButton", "TEntry", "TCombobox",
            "TCheckbutton", "TRadiobutton", "TLabelframe", "TLabelframe.Label",
            "TNotebook", "TNotebook.Tab", "Treeview", "TScrollbar", "TSeparator",
        ):
            try:
                style.configure(name, background="white")
            except Exception:
                pass
        style.configure("Treeview", fieldbackground="white", background="white")
        style.configure("TEntry", fieldbackground="white")
        style.configure("TCombobox", fieldbackground="white")
        style.map("TCombobox", fieldbackground=[("readonly", "white")])
        style.configure("TButton", background="#f0f0f0")
    except Exception:
        pass

def get_connection():
    return mysql.connector.connect(**DB_CONFIG)

def hash_password(password: str) -> str:
    return hashlib.sha256(password.encode("utf-8")).hexdigest()

def _ensure_database():
    cfg = {k: v for k, v in DB_CONFIG.items() if k != "database"}
    try:
        conn = mysql.connector.connect(**cfg)
        cur = conn.cursor()
        cur.execute(
            f"CREATE DATABASE IF NOT EXISTS `{DB_CONFIG['database']}` "
            f"CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
        conn.commit()
        cur.close()
        conn.close()
    except MySQLError as e:
        raise RuntimeError(
            f"Не удалось подключиться к MySQL ({DB_CONFIG['host']}:{DB_CONFIG['port']}).\n"
            f"Проверьте, что сервер запущен и параметры DB_CONFIG корректны.\n\n{e}"
        ) from e

def init_db():
    _ensure_database()
    conn = get_connection()
    cur = conn.cursor(dictionary=True)

    need_recreate = False
    cur.execute("SHOW TABLES LIKE 'games'")
    if cur.fetchone():
        cur.execute("SHOW COLUMNS FROM games LIKE 'genre_id'")
        if not cur.fetchone():
            need_recreate = True
        cur.execute("SHOW COLUMNS FROM clients LIKE 'created_by'")
        if not cur.fetchone():
            need_recreate = True
        cur.execute("SHOW TABLES LIKE 'tariff_games'")
        if not cur.fetchone():
            need_recreate = True
    else:
        need_recreate = True

    if need_recreate:
        # Отключаем проверки FK, чтобы удалить таблицы в любом порядке
        # (в т.ч. старые staff_clients / client_staff и т.п.)
        cur.execute("SET FOREIGN_KEY_CHECKS = 0")
        for tbl in (
            "payments", "subscriptions", "tariff_games",
            "client_staff", "staff_clients",
            "games", "tariffs", "clients", "staff",
            "genres", "platforms",
        ):
            cur.execute(f"DROP TABLE IF EXISTS `{tbl}`")
        cur.execute("SET FOREIGN_KEY_CHECKS = 1")
        conn.commit()

    cur.execute("""
        CREATE TABLE IF NOT EXISTS genres (
            id   INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(128) NOT NULL UNIQUE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS platforms (
            id   INT AUTO_INCREMENT PRIMARY KEY,
            name VARCHAR(128) NOT NULL UNIQUE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS staff (
            id            INT AUTO_INCREMENT PRIMARY KEY,
            login         VARCHAR(255) UNIQUE NOT NULL,
            password_hash VARCHAR(255) NOT NULL,
            full_name     VARCHAR(255) NOT NULL,
            role          ENUM('admin','manager') NOT NULL,
            created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS clients (
            id         INT AUTO_INCREMENT PRIMARY KEY,
            full_name  VARCHAR(255) NOT NULL,
            phone      VARCHAR(64)  NULL,
            email      VARCHAR(255) NULL,
            notes      TEXT         NULL,
            created_by INT          NULL,
            created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_clients_staff
                FOREIGN KEY (created_by) REFERENCES staff(id)
                ON DELETE SET NULL ON UPDATE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS games (
            id           INT AUTO_INCREMENT PRIMARY KEY,
            title        VARCHAR(255) NOT NULL,
            genre_id     INT          NULL,
            developer    VARCHAR(255) NULL,
            release_date DATE         NULL,
            platform_id  INT          NULL,
            description  TEXT         NULL,
            cover_file   VARCHAR(255) NULL,
            created_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_games_genre
                FOREIGN KEY (genre_id) REFERENCES genres(id)
                ON DELETE SET NULL ON UPDATE CASCADE,
            CONSTRAINT fk_games_platform
                FOREIGN KEY (platform_id) REFERENCES platforms(id)
                ON DELETE SET NULL ON UPDATE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS tariffs (
            id            INT AUTO_INCREMENT PRIMARY KEY,
            name          VARCHAR(255) NOT NULL,
            price         DECIMAL(10,2) NOT NULL,
            duration_days INT NOT NULL,
            description   TEXT NULL,
            is_active     TINYINT(1) DEFAULT 1,
            created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS tariff_games (
            tariff_id INT NOT NULL,
            game_id   INT NOT NULL,
            PRIMARY KEY (tariff_id, game_id),
            CONSTRAINT fk_tg_tariff
                FOREIGN KEY (tariff_id) REFERENCES tariffs(id)
                ON DELETE CASCADE ON UPDATE CASCADE,
            CONSTRAINT fk_tg_game
                FOREIGN KEY (game_id) REFERENCES games(id)
                ON DELETE CASCADE ON UPDATE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS subscriptions (
            id          INT AUTO_INCREMENT PRIMARY KEY,
            client_id   INT NOT NULL,
            tariff_id   INT NOT NULL,
            start_date  DATE NOT NULL,
            end_date    DATE NOT NULL,
            total_price DECIMAL(10,2) NOT NULL,
            status      ENUM('active','expired','cancelled') DEFAULT 'active',
            created_by  INT NULL,
            created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT fk_sub_client
                FOREIGN KEY (client_id) REFERENCES clients(id)
                ON DELETE CASCADE ON UPDATE CASCADE,
            CONSTRAINT fk_sub_tariff
                FOREIGN KEY (tariff_id) REFERENCES tariffs(id)
                ON DELETE RESTRICT ON UPDATE CASCADE,
            CONSTRAINT fk_sub_staff
                FOREIGN KEY (created_by) REFERENCES staff(id)
                ON DELETE SET NULL ON UPDATE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS payments (
            id              INT AUTO_INCREMENT PRIMARY KEY,
            subscription_id INT NOT NULL,
            amount          DECIMAL(10,2) NOT NULL,
            payment_date    DATETIME DEFAULT CURRENT_TIMESTAMP,
            method          VARCHAR(64) DEFAULT 'наличные',
            note            TEXT NULL,
            CONSTRAINT fk_pay_sub
                FOREIGN KEY (subscription_id) REFERENCES subscriptions(id)
                ON DELETE CASCADE ON UPDATE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    cur.execute("""
        CREATE TABLE IF NOT EXISTS client_staff (
            id INT AUTO_INCREMENT PRIMARY KEY,
            client_id INT NOT NULL,
            staff_id INT NOT NULL,
            assigned_at DATETIME DEFAULT CURRENT_TIMESTAMP,
            FOREIGN KEY (client_id) REFERENCES clients(id)
                ON DELETE CASCADE ON UPDATE CASCADE,
            FOREIGN KEY (staff_id) REFERENCES staff(id)
                ON DELETE CASCADE ON UPDATE CASCADE
        ) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4
    """)

    cur.execute("SELECT COUNT(*) AS c FROM genres")
    if cur.fetchone()["c"] == 0:
        cur.executemany(
            "INSERT INTO genres (name) VALUES (%s)",
            [("Экшен",), ("РПГ",), ("Гонки",), ("Пазл",),
             ("Стратегия",), ("Приключения",), ("Симулятор",)]
        )

    cur.execute("SELECT COUNT(*) AS c FROM platforms")
    if cur.fetchone()["c"] == 0:
        cur.executemany(
            "INSERT INTO platforms (name) VALUES (%s)",
            [("ПК",), ("Консоль",), ("Мобильные",)]
        )

    cur.execute("SELECT COUNT(*) AS c FROM staff")
    if cur.fetchone()["c"] == 0:
        cur.executemany(
            "INSERT INTO staff (login, password_hash, full_name, role) VALUES (%s,%s,%s,%s)",
            [
                ("admin",   hash_password("admin"),   "Администратор Системы", "admin"),
                ("manager", hash_password("manager"), "Менеджер Иванов",      "manager"),
            ],
        )

    cur.execute("SELECT COUNT(*) AS c FROM tariffs")
    if cur.fetchone()["c"] == 0:
        cur.executemany(
            "INSERT INTO tariffs (name, price, duration_days, description) VALUES (%s,%s,%s,%s)",
            [
                ("Базовый",  499.00,  30,  "Основная библиотека на 30 дней"),
                ("Стандарт", 899.00,  30,  "Расширенный каталог"),
                ("Премиум",  1499.00, 30,  "Полный каталог + новинки"),
                ("Годовой",  8990.00, 365, "Годовой доступ"),
            ],
        )

    cur.execute("SELECT COUNT(*) AS c FROM games")
    if cur.fetchone()["c"] == 0:
        cur.execute("SELECT id, name FROM genres")
        gmap = {r["name"]: r["id"] for r in cur.fetchall()}
        cur.execute("SELECT id, name FROM platforms")
        pmap = {r["name"]: r["id"] for r in cur.fetchall()}

        seed = [
            ("Cyber Adventure",  "Экшен",       "Neon Soft",      "2024-03-15", "ПК",         "Футуристический экшен"),
            ("Fantasy Quest",    "РПГ",         "Dragon Studios", "2023-11-20", "Консоль",    "Классическая RPG"),
            ("Space Racers",     "Гонки",       "Orbit Games",    "2025-01-10", "ПК",         "Космические гонки"),
            ("Puzzle Master",    "Пазл",        "Brain Works",    "2022-06-01", "Мобильные",  "Головоломки"),
            ("Strategy Empire",  "Стратегия",   "Warlords Inc",   "2024-09-05", "ПК",         "Глобальная стратегия"),
            ("Shadow Legion",    "Экшен",       "Dark Pixel",     "2023-05-12", "Консоль",    "Тёмный экшен"),
            ("Ocean Depths",     "Приключения", "Blue Wave",      "2024-07-22", "ПК",         "Подводные приключения"),
            ("City Builder Pro", "Симулятор",   "Urban Soft",     "2023-02-18", "ПК",         "Строительный симулятор"),
        ]
        for title, genre, dev, rdate, plat, desc in seed:
            cover = generate_cover(title, genre)
            cur.execute(
                "INSERT INTO games (title, genre_id, developer, release_date, "
                "platform_id, description, cover_file) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                (title, gmap.get(genre), dev, rdate, pmap.get(plat), desc, cover)
            )

        cur.execute("SELECT id, name FROM tariffs")
        tmap = {r["name"]: r["id"] for r in cur.fetchall()}
        cur.execute("SELECT id FROM games ORDER BY id")
        gids = [r["id"] for r in cur.fetchall()]
        links = []
        for tid_name, count in (("Базовый", 3), ("Стандарт", 5), ("Премиум", None), ("Годовой", None)):
            tid = tmap.get(tid_name)
            if not tid:
                continue
            for gid in (gids if count is None else gids[:count]):
                links.append((tid, gid))
        if links:
            cur.executemany(
                "INSERT IGNORE INTO tariff_games (tariff_id, game_id) VALUES (%s,%s)",
                links
            )
    else:
        cur.execute("SELECT id, title, genre_id, cover_file FROM games")
        for row in cur.fetchall():
            if not row["cover_file"] or not (COVERS_DIR / row["cover_file"]).exists():
                gname = ""
                if row["genre_id"]:
                    cur.execute("SELECT name FROM genres WHERE id=%s", (row["genre_id"],))
                    gr = cur.fetchone()
                    if gr:
                        gname = gr["name"]
                cur.execute(
                    "UPDATE games SET cover_file=%s WHERE id=%s",
                    (generate_cover(row["title"], gname), row["id"])
                )
    conn.commit()
    cur.close()
    conn.close()

def generate_cover(title: str, genre: str = "") -> str:
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in title)[:40]
    filename = f"{safe}.png"
    path = COVERS_DIR / filename
    if path.exists():
        return filename
    w, h = 180, 240
    img = Image.new("RGB", (w, h), random.choice(COVER_COLORS))
    draw = ImageDraw.Draw(img)
    draw.rectangle([4, 4, w - 5, h - 5], outline=(255, 255, 255), width=2)
    try:
        font_s = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 12)
        font_t = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 16)
    except Exception:
        font_s = font_t = ImageFont.load_default()
    if genre:
        draw.text((10, 12), genre.upper()[:18], fill=(220, 220, 220), font=font_s)
    lines, cur = [], ""
    for word in title.split():
        test = (cur + " " + word).strip()
        if len(test) > 14:
            if cur:
                lines.append(cur)
            cur = word
        else:
            cur = test
    if cur:
        lines.append(cur)
    y = 70
    for line in lines[:4]:
        draw.text((50, y), line, fill=(255, 255, 255), font=font_t)
        y += 22
    img.save(path, "PNG")
    return filename

def load_cover_image(filename, size=(140, 186)):
    p = COVERS_DIR / filename if filename else None
    if p and p.exists():
        try:
            img = Image.open(p).convert("RGB").resize(size, Image.Resampling.LANCZOS)
            return ImageTk.PhotoImage(img)
        except Exception:
            pass
    img = Image.new("RGB", size, (255, 255, 255))
    ImageDraw.Draw(img).rectangle([0, 0, size[0] - 1, size[1] - 1], outline=(200, 200, 200))
    return ImageTk.PhotoImage(img)

def calc_end(start: str, days: int) -> str:
    return (datetime.strptime(start, "%Y-%m-%d") + timedelta(days=days)).strftime("%Y-%m-%d")

def is_active(start, end) -> bool:
    today = datetime.now().strftime("%Y-%m-%d")
    s = start.strftime("%Y-%m-%d") if hasattr(start, "strftime") else str(start)[:10]
    e = end.strftime("%Y-%m-%d") if hasattr(end, "strftime") else str(end)[:10]
    return s <= today <= e

def fetchone(sql, params=None):
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute(sql, params or ())
    row = cur.fetchone()
    cur.close()
    conn.close()
    return row

def fetchall(sql, params=None):
    conn = get_connection()
    cur = conn.cursor(dictionary=True)
    cur.execute(sql, params or ())
    rows = cur.fetchall()
    cur.close()
    conn.close()
    return rows

def execute(sql, params=None, commit=True):
    conn = get_connection()
    cur = conn.cursor()
    cur.execute(sql, params or ())
    last_id = cur.lastrowid
    if commit:
        conn.commit()
    cur.close()
    conn.close()
    return last_id

def get_genre_names():
    return [r["name"] for r in fetchall("SELECT name FROM genres ORDER BY name")]


def get_platform_names():
    return [r["name"] for r in fetchall("SELECT name FROM platforms ORDER BY name")]


def get_genre_id(name: str, create: bool = True):
    if not name:
        return None
    row = fetchone("SELECT id FROM genres WHERE name=%s", (name,))
    if row:
        return row["id"]
    if create:
        return execute("INSERT INTO genres (name) VALUES (%s)", (name,))
    return None


def get_platform_id(name: str, create: bool = True):
    if not name:
        return None
    row = fetchone("SELECT id FROM platforms WHERE name=%s", (name,))
    if row:
        return row["id"]
    if create:
        return execute("INSERT INTO platforms (name) VALUES (%s)", (name,))
    return None


class LoginWindow:
    def __init__(self, root):
        self.root = root
        root.title("Сервис подписки на игры - Вход")
        root.geometry(f"{WINDOW_W}x{WINDOW_H}")
        root.minsize(900, 600)
        apply_white_style(root)
        self._center()

        card = ttk.Frame(root, padding=40)
        card.place(relx=0.5, rely=0.5, anchor=tk.CENTER)

        ttk.Label(card, text="Сервис подписки на игры",
                  font=("Arial", 20, "bold")).pack(pady=(0, 8))
        ttk.Label(card, text="Добро пожаловать",
                  font=("Arial", 12)).pack(pady=(0, 28))

        ttk.Label(card, text="Логин:").pack(anchor=tk.W)
        self.login_e = ttk.Entry(card, width=36, font=("Arial", 12))
        self.login_e.pack(pady=(4, 14), ipady=4)
        self.login_e.focus()

        ttk.Label(card, text="Пароль:").pack(anchor=tk.W)
        self.pass_e = ttk.Entry(card, width=36, show="*", font=("Arial", 12))
        self.pass_e.pack(pady=(4, 22), ipady=4)

        bf = ttk.Frame(card)
        bf.pack(fill=tk.X)
        ttk.Button(bf, text="Войти", command=self._login).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 6), ipady=6)
        ttk.Button(bf, text="Выход", command=root.destroy).pack(
            side=tk.LEFT, expand=True, fill=tk.X, ipady=6)

        ttk.Label(card, text="admin / admin    |    manager / manager",
                  font=("Arial", 9), foreground="gray").pack(pady=(18, 0))
        root.bind("<Return>", lambda e: self._login())

    def _center(self):
        self.root.update_idletasks()
        x = (self.root.winfo_screenwidth() - WINDOW_W) // 2
        y = (self.root.winfo_screenheight() - WINDOW_H) // 2
        self.root.geometry(f"{WINDOW_W}x{WINDOW_H}+{x}+{y}")

    def _login(self):
        login = self.login_e.get().strip()
        password = self.pass_e.get()
        if not login or not password:
            messagebox.showwarning("Ошибка", "Введите логин и пароль")
            return
        try:
            user = fetchone("SELECT * FROM staff WHERE login=%s", (login,))
        except MySQLError as e:
            messagebox.showerror("Ошибка БД", f"Нет связи с MySQL:\n{e}")
            return
        if user and user["password_hash"] == hash_password(password):
            self.root.destroy()
            main = tk.Tk()
            App(main, dict(user))
            main.mainloop()
        else:
            messagebox.showerror("Ошибка", "Неверный логин или пароль")


# приложение
class App:
    def __init__(self, root, user: dict):
        self.root = root
        self.user = user
        self.is_admin = user["role"] == "admin"
        root.title(f"Сервис подписки на игры - ({user['role']})")
        root.geometry(f"{WINDOW_W}x{WINDOW_H}")
        root.minsize(900, 600)
        apply_white_style(root)
        self._center()

        # Навигация
        nav = ttk.Frame(root, padding=6)
        nav.pack(side=tk.TOP, fill=tk.X)
        ttk.Button(nav, text="Каталог", command=self.show_catalog).pack(side=tk.LEFT, padx=3)
        ttk.Button(nav, text="Клиенты", command=self.show_clients).pack(side=tk.LEFT, padx=3)
        if self.is_admin:
            ttk.Button(nav, text="Менеджеры", command=self.show_managers).pack(side=tk.LEFT, padx=3)
            ttk.Button(nav, text="Тарифы", command=self.show_tariffs).pack(side=tk.LEFT, padx=3)
            ttk.Button(nav, text="Создать отчёт", command=self.show_reports).pack(side=tk.LEFT, padx=3)
        ttk.Button(nav, text="Выйти", command=self._logout).pack(side=tk.RIGHT, padx=3)

        self.content = ttk.Frame(root, padding=10)
        self.content.pack(fill=tk.BOTH, expand=True)
        self.frame = None
        self._photos = []
        self.show_home()

    def _center(self):
        self.root.update_idletasks()
        x = (self.root.winfo_screenwidth() - WINDOW_W) // 2
        y = (self.root.winfo_screenheight() - WINDOW_H) // 2
        self.root.geometry(f"{WINDOW_W}x{WINDOW_H}+{x}+{y}")

    def _clear(self):
        if self.frame:
            self.frame.destroy()
        self._photos.clear()
        self.frame = ttk.Frame(self.content)
        self.frame.pack(fill=tk.BOTH, expand=True)

    def _logout(self):
        self.root.destroy()
        r = tk.Tk()
        LoginWindow(r)
        r.mainloop()

    def _photo(self, filename, size=(140, 186)):
        img = load_cover_image(filename, size)
        self._photos.append(img)
        return img

    # главная
    def show_home(self):
        self._clear()
        f = self.frame

        center = ttk.Frame(f)
        center.pack(expand=True)

        ttk.Label(center, text="Одна подписка - сотни игр",
                  font=("Arial", 24, "bold")).pack(pady=(30, 16))
        ttk.Button(center, text="Оформить подписку",
                   command=self.show_clients).pack(ipadx=28, ipady=10)

        ttk.Label(f, text="Популярное", font=("Arial", 11)).pack(pady=(10, 8))
        covers = ttk.Frame(f)
        covers.pack(pady=(0, 10))

        games = fetchall(
            "SELECT g.title, gen.name AS genre, g.cover_file "
            "FROM games g LEFT JOIN genres gen ON gen.id = g.genre_id "
            "ORDER BY RAND() LIMIT 6"
        )
        for i, g in enumerate(games):
            card = ttk.Frame(covers, padding=4)
            card.grid(row=0, column=i, padx=8)
            ttk.Label(card, image=self._photo(g["cover_file"], (130, 175))).pack()
            ttk.Label(card, text=(g["title"] or "")[:16],
                      font=("Arial", 9, "bold")).pack(pady=(3, 0))
            if g["genre"]:
                ttk.Label(card, text=g["genre"], font=("Arial", 8),
                          foreground="gray").pack()

        role_lbl = ttk.Label(
            f,
            text=f"{self.user['full_name']}  -  роль: {self.user['role']}",
            font=("Arial", 9), foreground="gray",
        )
        role_lbl.place(relx=1.0, rely=1.0, anchor=tk.SE, x=-8, y=-4)

    # каталог
    def show_catalog(self):
        self._clear()
        f = self.frame

        top = ttk.Frame(f)
        top.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(top, text="Каталог игр", font=("Arial", 14, "bold")).pack(side=tk.LEFT)
        if self.is_admin:
            ttk.Button(top, text="Добавить", command=lambda: self._game_form()).pack(side=tk.RIGHT)

        # Фильтры
        left = ttk.LabelFrame(f, text="Фильтры", padding=8)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))

        ttk.Label(left, text="Жанр", font=("Arial", 10, "bold")).pack(anchor=tk.W)
        self._genre_vars = {}
        for g in get_genre_names():
            v = tk.BooleanVar(value=False)
            self._genre_vars[g] = v
            ttk.Checkbutton(left, text=g, variable=v).pack(anchor=tk.W)

        ttk.Separator(left).pack(fill=tk.X, pady=6)
        ttk.Label(left, text="Платформа", font=("Arial", 10, "bold")).pack(anchor=tk.W)
        self._plat_vars = {}
        for p in get_platform_names():
            v = tk.BooleanVar(value=False)
            self._plat_vars[p] = v
            ttk.Checkbutton(left, text=p, variable=v).pack(anchor=tk.W)

        ttk.Separator(left).pack(fill=tk.X, pady=6)
        ttk.Label(left, text="Поиск:").pack(anchor=tk.W)
        self._search = ttk.Entry(left, width=18)
        self._search.pack(fill=tk.X, pady=(2, 6))

        bf = ttk.Frame(left)
        bf.pack(fill=tk.X)
        ttk.Button(bf, text="Сбросить", command=self._reset_filters).pack(
            side=tk.LEFT, expand=True, fill=tk.X, padx=(0, 2))
        ttk.Button(bf, text="Применить", command=self._refresh_cards).pack(
            side=tk.LEFT, expand=True, fill=tk.X)

        # Карточки
        right = ttk.Frame(f)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._canvas = tk.Canvas(right, highlightthickness=0, bg="white")
        sb = ttk.Scrollbar(right, orient=tk.VERTICAL, command=self._canvas.yview)
        self._canvas.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self._canvas.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._inner = ttk.Frame(self._canvas)
        self._canvas.create_window((0, 0), window=self._inner, anchor=tk.NW)
        self._inner.bind("<Configure>",
                         lambda e: self._canvas.configure(scrollregion=self._canvas.bbox("all")))
        self._canvas.bind("<Configure>", lambda e: self._refresh_cards())

        self._refresh_cards()

    def _reset_filters(self):
        for v in self._genre_vars.values():
            v.set(False)
        for v in self._plat_vars.values():
            v.set(False)
        self._search.delete(0, tk.END)
        self._refresh_cards()

    def _refresh_cards(self, event=None):
        for w in self._inner.winfo_children():
            w.destroy()

        genres = [g for g, v in self._genre_vars.items() if v.get()]
        plats = [p for p, v in self._plat_vars.items() if v.get()]
        search = self._search.get().strip()

        q = """
            SELECT g.*, gen.name AS genre_name, pl.name AS platform_name
            FROM games g
            LEFT JOIN genres gen ON gen.id = g.genre_id
            LEFT JOIN platforms pl ON pl.id = g.platform_id
            WHERE 1=1
        """
        params = []
        if genres:
            q += f" AND gen.name IN ({','.join(['%s'] * len(genres))})"
            params.extend(genres)
        if plats:
            q += f" AND pl.name IN ({','.join(['%s'] * len(plats))})"
            params.extend(plats)
        if search:
            q += " AND (g.title LIKE %s OR g.developer LIKE %s)"
            params += [f"%{search}%", f"%{search}%"]
        q += " ORDER BY g.title"

        games = fetchall(q, params)

        self._canvas.update_idletasks()
        avail = max(self._canvas.winfo_width(), 400)
        cols = max(1, avail // 180)

        for i, g in enumerate(games):
            card = ttk.Frame(self._inner, padding=8)
            card.grid(row=i // cols, column=i % cols, padx=10, pady=10, sticky=tk.N)
            ttk.Label(card, image=self._photo(g["cover_file"], (150, 200))).pack()
            ttk.Label(card, text=g["title"], font=("Arial", 10, "bold"),
                      wraplength=150).pack(pady=(6, 0))
            ttk.Label(card, text=g["genre_name"] or "", font=("Arial", 9),
                      foreground="gray").pack()
            tnames = fetchall(
                "SELECT t.name FROM tariff_games tg "
                "JOIN tariffs t ON t.id = tg.tariff_id "
                "WHERE tg.game_id=%s ORDER BY t.price",
                (g["id"],)
            )
            if tnames:
                ttk.Label(
                    card,
                    text=", ".join(r["name"] for r in tnames)[:28],
                    font=("Arial", 8), foreground="#2a6",
                ).pack()
            if self.is_admin:
                ttk.Button(card, text="Редактировать",
                           command=lambda gid=g["id"]: self._edit_game(gid)).pack(
                    pady=(8, 0), fill=tk.X)

        self._inner.update_idletasks()
        self._canvas.configure(scrollregion=self._canvas.bbox("all"))

    def _edit_game(self, gid):
        game = fetchone(
            "SELECT g.*, gen.name AS genre_name, pl.name AS platform_name "
            "FROM games g "
            "LEFT JOIN genres gen ON gen.id = g.genre_id "
            "LEFT JOIN platforms pl ON pl.id = g.platform_id "
            "WHERE g.id=%s", (gid,)
        )
        if game:
            self._game_form(dict(game))

    def _delete_game(self, gid, win=None):
        if not messagebox.askyesno("Подтверждение", "Удалить эту игру?"):
            return
        execute("DELETE FROM games WHERE id=%s", (gid,))
        if win:
            win.destroy()
        self._refresh_cards()

    def _game_form(self, game=None):
        win = tk.Toplevel(self.root)
        win.title("Редактировать игру" if game else "Добавить игру")
        win.geometry("520x640")
        win.transient(self.root)
        win.grab_set()

        # Обложка
        cf = ttk.LabelFrame(win, text="Обложка", padding=8)
        cf.pack(fill=tk.X, padx=12, pady=8)
        cover_path = [game.get("cover_file") if game else None]
        preview = ttk.Label(cf)
        preview.pack(side=tk.LEFT, padx=4)

        def upd_preview():
            img = self._photo(cover_path[0], (90, 120))
            preview.configure(image=img)
            preview.image = img

        def choose():
            p = filedialog.askopenfilename(
                title="Выберите обложку",
                filetypes=[("Изображения", "*.png *.jpg *.jpeg *.gif *.bmp *.webp"),
                           ("Все", "*.*")])
            if not p:
                return
            ext = Path(p).suffix.lower() or ".png"
            safe = "".join(c if c.isalnum() or c in "-_" else "_"
                           for c in (game["title"] if game else "new"))[:30]
            name = f"{safe}_{int(datetime.now().timestamp())}{ext}"
            dest = COVERS_DIR / name
            shutil.copy2(p, dest)
            try:
                img = Image.open(dest).convert("RGB")
                png = name.rsplit(".", 1)[0] + ".png"
                img.save(COVERS_DIR / png, "PNG")
                if png != name:
                    dest.unlink(missing_ok=True)
                cover_path[0] = png
            except Exception:
                cover_path[0] = name
            upd_preview()

        def clear_c():
            cover_path[0] = None
            upd_preview()

        btns = ttk.Frame(cf)
        btns.pack(side=tk.LEFT, padx=10)
        ttk.Button(btns, text="Выбрать файл…", command=choose).pack(pady=2, fill=tk.X)
        ttk.Button(btns, text="Убрать обложку", command=clear_c).pack(pady=2, fill=tk.X)
        upd_preview()

        # поля
        form = ttk.Frame(win, padding=8)
        form.pack(fill=tk.BOTH, expand=True, padx=8)

        def row(r, label, widget):
            ttk.Label(form, text=label).grid(row=r, column=0, sticky=tk.W, pady=4)
            widget.grid(row=r, column=1, sticky=tk.EW, pady=4)

        title_e = ttk.Entry(form, width=36)
        row(0, "Название *", title_e)
        if game:
            title_e.insert(0, game.get("title") or "")

        genre_e = ttk.Combobox(form, values=get_genre_names(), width=34)
        row(1, "Жанр", genre_e)
        if game and game.get("genre_name"):
            genre_e.set(game["genre_name"])

        dev_e = ttk.Entry(form, width=36)
        row(2, "Разработчик", dev_e)
        if game:
            dev_e.insert(0, game.get("developer") or "")

        date_e = ttk.Entry(form, width=36)
        row(3, "Дата выхода", date_e)
        if game and game.get("release_date"):
            rd = game["release_date"]
            date_e.insert(0, rd.strftime("%Y-%m-%d") if hasattr(rd, "strftime") else str(rd)[:10])

        plat_e = ttk.Combobox(form, values=get_platform_names(), width=34)
        row(4, "Платформа", plat_e)
        if game and game.get("platform_name"):
            plat_e.set(game["platform_name"])

        desc_e = tk.Text(form, width=36, height=2)
        row(5, "Описание", desc_e)
        if game and game.get("description"):
            desc_e.insert("1.0", game["description"])
        form.columnconfigure(1, weight=1)

        tf = ttk.LabelFrame(win, text="Доступна по тарифам", padding=8)
        tf.pack(fill=tk.X, padx=12, pady=(0, 6))
        all_tariffs = fetchall(
            "SELECT id, name, price, duration_days FROM tariffs WHERE is_active=1 ORDER BY price"
        )
        tariff_vars = {}
        selected_ids = set()
        if game:
            rows = fetchall(
                "SELECT tariff_id FROM tariff_games WHERE game_id=%s", (game["id"],)
            )
            selected_ids = {r["tariff_id"] for r in rows}
        for t in all_tariffs:
            v = tk.BooleanVar(value=(t["id"] in selected_ids))
            tariff_vars[t["id"]] = v
            label = f"{t['name']} - {float(t['price']):.0f} ₽ / {t['duration_days']} дн."
            ttk.Checkbutton(tf, text=label, variable=v).pack(anchor=tk.W)

        def save():
            title = title_e.get().strip()
            if not title:
                messagebox.showwarning("Ошибка", "Название обязательно")
                return
            genre_name = genre_e.get().strip()
            plat_name = plat_e.get().strip()
            gid = get_genre_id(genre_name) if genre_name else None
            pid = get_platform_id(plat_name) if plat_name else None
            raw_date = date_e.get().strip()
            release = None
            if raw_date:
                try:
                    datetime.strptime(raw_date, "%Y-%m-%d")
                    release = raw_date
                except ValueError:
                    messagebox.showwarning(
                        "Ошибка", "Дата выхода: формат ГГГГ-ММ-ДД (например 2024-03-15)")
                    return
            data = (title, gid, dev_e.get().strip() or None,
                    release, pid,
                    desc_e.get("1.0", tk.END).strip() or None, cover_path[0])
            chosen = [tid for tid, var in tariff_vars.items() if var.get()]
            try:
                if game:
                    execute(
                        "UPDATE games SET title=%s, genre_id=%s, developer=%s, "
                        "release_date=%s, platform_id=%s, description=%s, cover_file=%s "
                        "WHERE id=%s",
                        (*data, game["id"]))
                    game_id = game["id"]
                    execute("DELETE FROM tariff_games WHERE game_id=%s", (game_id,))
                else:
                    game_id = execute(
                        "INSERT INTO games (title, genre_id, developer, release_date, "
                        "platform_id, description, cover_file) VALUES (%s,%s,%s,%s,%s,%s,%s)",
                        data)
                for tid in chosen:
                    execute(
                        "INSERT INTO tariff_games (tariff_id, game_id) VALUES (%s,%s)",
                        (tid, game_id))
            except MySQLError as e:
                messagebox.showerror("Ошибка БД", f"Не удалось сохранить игру:\n{e}")
                return
            win.destroy()
            try:
                self._refresh_cards()
            except Exception:
                pass

        bot = ttk.Frame(win)
        bot.pack(pady=10)
        ttk.Button(bot, text="Сохранить", command=save).pack(side=tk.LEFT, padx=6)
        if game:
            ttk.Button(bot, text="Удалить игру",
                       command=lambda: self._delete_game(game["id"], win)).pack(
                side=tk.LEFT, padx=6)


    # клиенты
    def show_clients(self):
        self._clear()
        f = self.frame

        top = ttk.Frame(f)
        top.pack(fill=tk.X, pady=(0, 6))
        ttk.Label(top, text="Клиенты", font=("Arial", 14, "bold")).pack(side=tk.LEFT)
        ttk.Button(top, text="Новый клиент", command=self._clear_client).pack(side=tk.RIGHT)

        # Список
        left = ttk.LabelFrame(f, text="Список клиентов", padding=5)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 8))

        cols = ("id", "full_name", "phone", "email")
        self._ctree = ttk.Treeview(left, columns=cols, show="headings", height=16)
        for c, t, w in [("id", "ID", 40), ("full_name", "ФИО", 180),
                        ("phone", "Телефон", 110), ("email", "Email", 150)]:
            self._ctree.heading(c, text=t)
            self._ctree.column(c, width=w)
        self._ctree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._ctree.bind("<<TreeviewSelect>>", lambda e: self._on_client())
        sb = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self._ctree.yview)
        self._ctree.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        ttk.Button(left, text="Удалить клиента", command=self._del_client).pack(pady=5)

        # Карточка
        right = ttk.LabelFrame(f, text="Карточка клиента / Оформление", padding=8)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)

        self._cname = ttk.Entry(right, width=30)
        self._cphone = ttk.Entry(right, width=30)
        self._cemail = ttk.Entry(right, width=30)
        self._cnotes = tk.Text(right, width=30, height=3)
        for i, (lbl, w) in enumerate([
            ("ФИО *", self._cname), ("Телефон", self._cphone),
            ("Email", self._cemail), ("Заметки", self._cnotes)
        ]):
            ttk.Label(right, text=lbl).grid(row=i, column=0, sticky=tk.W, pady=2)
            w.grid(row=i, column=1, sticky=tk.EW, pady=2)

        ttk.Separator(right).grid(row=4, column=0, columnspan=2, sticky=tk.EW, pady=8)

        ttk.Label(right, text="Тариф *").grid(row=5, column=0, sticky=tk.W, pady=2)
        self._ctariff = ttk.Combobox(right, state="readonly", width=28)
        self._ctariff.grid(row=5, column=1, sticky=tk.EW, pady=2)
        self._load_tariffs()

        ttk.Label(right, text="Дата начала").grid(row=6, column=0, sticky=tk.W, pady=2)
        self._cstart = ttk.Entry(right, width=30)
        self._cstart.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self._cstart.grid(row=6, column=1, sticky=tk.EW, pady=2)

        ttk.Label(right, text="Скидка, %").grid(row=7, column=0, sticky=tk.W, pady=2)
        self._cdiscount = ttk.Entry(right, width=30)
        self._cdiscount.insert(0, "0")
        self._cdiscount.grid(row=7, column=1, sticky=tk.EW, pady=2)

        bf = ttk.Frame(right)
        bf.grid(row=8, column=0, columnspan=2, pady=10)
        ttk.Button(bf, text="Сохранить клиента", command=self._save_client).pack(
            side=tk.LEFT, padx=3)
        ttk.Button(bf, text="Оформить подписку", command=self._create_sub).pack(
            side=tk.LEFT, padx=3)

        ttk.Label(right, text="История подписок:").grid(
            row=9, column=0, columnspan=2, sticky=tk.W, pady=(8, 2))
        self._stree = ttk.Treeview(
            right, columns=("id", "tariff", "start", "end", "price", "status", "days"),
            show="headings", height=5)
        for c, t, w in [("id", "ID", 30), ("tariff", "Тариф", 90), ("start", "Начало", 80),
                        ("end", "Конец", 80), ("price", "Сумма", 65), ("status", "Статус", 70),
                        ("days", "Ост.дн.", 55)]:
            self._stree.heading(c, text=t)
            self._stree.column(c, width=w)
        self._stree.grid(row=10, column=0, columnspan=2, sticky=tk.EW)

        sbf = ttk.Frame(right)
        sbf.grid(row=11, column=0, columnspan=2, pady=4)
        ttk.Button(sbf, text="Отменить подписку", command=self._cancel_sub).pack(
            side=tk.LEFT, padx=2)
        if self.is_admin:
            ttk.Button(sbf, text="Удалить подписку", command=self._delete_sub).pack(
                side=tk.LEFT, padx=2)

        ttk.Label(right, text="История платежей:").grid(
            row=12, column=0, columnspan=2, sticky=tk.W, pady=(8, 2))
        self._ptree = ttk.Treeview(
            right, columns=("id", "date", "amount", "method", "note"),
            show="headings", height=4)
        for c, t, w in [("id", "ID", 35), ("date", "Дата", 120), ("amount", "Сумма", 80),
                        ("method", "Способ", 90), ("note", "Заметка", 120)]:
            self._ptree.heading(c, text=t)
            self._ptree.column(c, width=w)
        self._ptree.grid(row=13, column=0, columnspan=2, sticky=tk.EW)
        right.columnconfigure(1, weight=1)

        self._sel_cid = None
        self._refresh_clients()

    def _load_tariffs(self):
        self._tariffs = fetchall(
            "SELECT id, name, price, duration_days FROM tariffs "
            "WHERE is_active=1 ORDER BY price"
        )
        self._ctariff["values"] = [
            f"{t['name']} - {float(t['price']):.0f} ₽ / {t['duration_days']} дн."
            for t in self._tariffs
        ]
        if self._tariffs:
            self._ctariff.current(0)

    def _refresh_clients(self):
        self._ctree.delete(*self._ctree.get_children())
        for r in fetchall("SELECT * FROM clients ORDER BY full_name"):
            self._ctree.insert("", tk.END, values=(
                r["id"], r["full_name"], r["phone"] or "", r["email"] or ""))

    def _clear_client(self):
        self._sel_cid = None
        for e in (self._cname, self._cphone, self._cemail):
            e.delete(0, tk.END)
        self._cnotes.delete("1.0", tk.END)
        self._cstart.delete(0, tk.END)
        self._cstart.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self._cdiscount.delete(0, tk.END)
        self._cdiscount.insert(0, "0")
        self._stree.delete(*self._stree.get_children())
        self._ptree.delete(*self._ptree.get_children())
        for item in self._ctree.selection():
            self._ctree.selection_remove(item)
        self._cname.focus()

    def _on_client(self):
        sel = self._ctree.selection()
        if not sel:
            return
        cid = self._ctree.item(sel[0])["values"][0]
        self._sel_cid = cid
        cl = fetchone("SELECT * FROM clients WHERE id=%s", (cid,))
        if cl:
            self._cname.delete(0, tk.END)
            self._cname.insert(0, cl["full_name"])
            self._cphone.delete(0, tk.END)
            self._cphone.insert(0, cl["phone"] or "")
            self._cemail.delete(0, tk.END)
            self._cemail.insert(0, cl["email"] or "")
            self._cnotes.delete("1.0", tk.END)
            self._cnotes.insert("1.0", cl["notes"] or "")
        self._stree.delete(*self._stree.get_children())
        today = datetime.now().date()
        for r in fetchall("""
            SELECT s.id, t.name, s.start_date, s.end_date, s.total_price, s.status
            FROM subscriptions s
            JOIN tariffs t ON t.id = s.tariff_id
            WHERE s.client_id = %s
            ORDER BY s.start_date DESC
        """, (cid,)):
            st = r["status"]
            if st == "active" and not is_active(r["start_date"], r["end_date"]):
                st = "expired"
                # синхронизируем статус в БД
                execute("UPDATE subscriptions SET status='expired' WHERE id=%s", (r["id"],))
            sd = r["start_date"]
            ed = r["end_date"]
            sd = sd.strftime("%Y-%m-%d") if hasattr(sd, "strftime") else str(sd)[:10]
            ed = ed.strftime("%Y-%m-%d") if hasattr(ed, "strftime") else str(ed)[:10]
            try:
                ed_date = ed if isinstance(ed, str) else str(ed)[:10]
                end_d = datetime.strptime(ed_date, "%Y-%m-%d").date()
                days_left = (end_d - today).days if st == "active" else 0
                if days_left < 0:
                    days_left = 0
            except Exception:
                days_left = ""
            self._stree.insert("", tk.END, values=(
                r["id"], r["name"], sd, ed, f"{float(r['total_price']):.2f}", st, days_left))

        self._ptree.delete(*self._ptree.get_children())
        for r in fetchall("""
            SELECT p.id, p.payment_date, p.amount, p.method, p.note
            FROM payments p
            JOIN subscriptions s ON s.id = p.subscription_id
            WHERE s.client_id = %s
            ORDER BY p.payment_date DESC
        """, (cid,)):
            pd = r["payment_date"]
            pd = pd.strftime("%Y-%m-%d %H:%M") if hasattr(pd, "strftime") else str(pd)[:16]
            self._ptree.insert("", tk.END, values=(
                r["id"], pd, f"{float(r['amount']):.2f}",
                r["method"] or "", (r["note"] or "")[:40]))

    def _save_client(self):
        name = self._cname.get().strip()
        if not name:
            messagebox.showwarning("Ошибка", "ФИО обязательно")
            return
        phone = self._cphone.get().strip()
        email = self._cemail.get().strip()
        notes = self._cnotes.get("1.0", tk.END).strip()
        if self._sel_cid:
            execute(
                "UPDATE clients SET full_name=%s, phone=%s, email=%s, notes=%s WHERE id=%s",
                (name, phone, email, notes, self._sel_cid))
        else:
            self._sel_cid = execute(
                "INSERT INTO clients (full_name, phone, email, notes, created_by) "
                "VALUES (%s,%s,%s,%s,%s)",
                (name, phone, email, notes, self.user["id"]))
        messagebox.showinfo("Успех", "Клиент сохранён")
        self._refresh_clients()

    def _create_sub(self):
        if not self._sel_cid:
            if not self._cname.get().strip():
                messagebox.showwarning("Ошибка", "Укажите ФИО клиента")
                return
            self._save_client()
        if not self._tariffs:
            messagebox.showwarning("Ошибка", "Нет тарифов")
            return
        t = self._tariffs[self._ctariff.current()]
        start = self._cstart.get().strip()
        try:
            datetime.strptime(start, "%Y-%m-%d")
        except ValueError:
            messagebox.showwarning("Ошибка", "Неверный формат даты (ГГГГ-ММ-ДД)")
            return
        try:
            discount = float(self._cdiscount.get().replace(",", ".").strip() or "0")
        except ValueError:
            messagebox.showwarning("Ошибка", "Скидка должна быть числом")
            return
        if discount < 0 or discount > 100:
            messagebox.showwarning("Ошибка", "Скидка должна быть от 0 до 100 %")
            return
        end = calc_end(start, t["duration_days"])

        # total_price = base_price * (1 - discount / 100)
        price = float(t["price"]) * (1 - discount / 100)
        note = f"скидка {discount:.0f}%" if discount else None
        sub_id = execute(
            "INSERT INTO subscriptions (client_id, tariff_id, start_date, end_date, "
            "total_price, status, created_by) VALUES (%s,%s,%s,%s,%s,'active',%s)",
            (self._sel_cid, t["id"], start, end, price, self.user["id"]))
        execute(
            "INSERT INTO payments (subscription_id, amount, method, note) VALUES (%s,%s,%s,%s)",
            (sub_id, price, "наличные", note))
        msg = f"Подписка до {end}\nСумма: {price:.2f} ₽"
        if discount:
            msg += f" (скидка {discount:.0f}%)"
        messagebox.showinfo("Успех", msg)
        self._on_client()

    def _cancel_sub(self):
        sel = self._stree.selection()
        if not sel:
            messagebox.showinfo("Инфо", "Выберите подписку")
            return
        sid = self._stree.item(sel[0])["values"][0]
        status = self._stree.item(sel[0])["values"][5]
        if status == "cancelled":
            messagebox.showinfo("Инфо", "Подписка уже отменена")
            return
        if not messagebox.askyesno("Подтверждение", "Отменить выбранную подписку?"):
            return
        execute("UPDATE subscriptions SET status='cancelled' WHERE id=%s", (sid,))
        messagebox.showinfo("Успех", "Подписка отменена")
        if self._sel_cid:
            self._on_client()

    def _delete_sub(self):
        if not self.is_admin:
            return
        sel = self._stree.selection()
        if not sel:
            messagebox.showinfo("Инфо", "Выберите подписку")
            return
        sid = self._stree.item(sel[0])["values"][0]
        if not messagebox.askyesno(
            "Подтверждение",
            "Удалить подписку и связанные платежи? Это действие необратимо."
        ):
            return
        execute("DELETE FROM subscriptions WHERE id=%s", (sid,))
        messagebox.showinfo("Успех", "Подписка удалена")
        if self._sel_cid:
            self._on_client()

    def _del_client(self):
        sel = self._ctree.selection()
        if not sel:
            messagebox.showinfo("Инфо", "Выберите клиента")
            return
        if not messagebox.askyesno("Подтверждение", "Удалить клиента и все его подписки?"):
            return
        cid = self._ctree.item(sel[0])["values"][0]
        execute("DELETE FROM clients WHERE id=%s", (cid,))
        self._clear_client()
        self._refresh_clients()

    # менеджеры
    def show_managers(self):
        if not self.is_admin:
            return
        self._clear()
        f = self.frame
        ttk.Label(f, text="Менеджеры", font=("Arial", 14, "bold")).pack(
            anchor=tk.W, pady=(0, 6))

        left = ttk.LabelFrame(f, text="Текущие менеджеры", padding=5)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 8))
        self._mtree = ttk.Treeview(
            left, columns=("id", "login", "full_name", "role"),
            show="headings", height=16)
        for c, t, w in [("id", "ID", 40), ("login", "Логин", 100),
                        ("full_name", "ФИО", 180), ("role", "Роль", 80)]:
            self._mtree.heading(c, text=t)
            self._mtree.column(c, width=w)
        self._mtree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self._mtree.yview)
        self._mtree.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        ttk.Button(left, text="Удалить", command=self._del_mgr).pack(pady=5)

        right = ttk.LabelFrame(f, text="Оформить нового менеджера", padding=10)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._mlogin = ttk.Entry(right, width=28)
        self._mpass = ttk.Entry(right, width=28, show="*")
        self._mname = ttk.Entry(right, width=28)
        self._mrole = ttk.Combobox(
            right, values=["manager", "admin"], state="readonly", width=26)
        self._mrole.set("manager")
        for i, (lbl, w) in enumerate([
            ("Логин *", self._mlogin), ("Пароль *", self._mpass),
            ("ФИО *", self._mname), ("Роль", self._mrole)
        ]):
            ttk.Label(right, text=lbl).grid(row=i, column=0, sticky=tk.W, pady=4)
            w.grid(row=i, column=1, pady=4)
        ttk.Button(right, text="Оформить", command=self._add_mgr).grid(
            row=4, column=0, columnspan=2, pady=12)
        self._refresh_mgrs()

    def _refresh_mgrs(self):
        self._mtree.delete(*self._mtree.get_children())
        for r in fetchall(
                "SELECT id, login, full_name, role FROM staff ORDER BY role, full_name"):
            self._mtree.insert("", tk.END, values=(
                r["id"], r["login"], r["full_name"], r["role"]))

    def _add_mgr(self):
        login = self._mlogin.get().strip()
        pw = self._mpass.get()
        name = self._mname.get().strip()
        role = self._mrole.get()
        if not login or not pw or not name:
            messagebox.showwarning("Ошибка", "Заполните все поля")
            return
        try:
            execute(
                "INSERT INTO staff (login, password_hash, full_name, role) "
                "VALUES (%s,%s,%s,%s)",
                (login, hash_password(pw), name, role))
            messagebox.showinfo("Успех", "Сотрудник добавлен")
            self._mlogin.delete(0, tk.END)
            self._mpass.delete(0, tk.END)
            self._mname.delete(0, tk.END)
            self._refresh_mgrs()
        except MySQLError as e:
            if e.errno == 1062:
                messagebox.showerror("Ошибка", "Логин уже существует")
            else:
                messagebox.showerror("Ошибка", str(e))

    def _del_mgr(self):
        sel = self._mtree.selection()
        if not sel:
            return
        mid = self._mtree.item(sel[0])["values"][0]
        if mid == self.user["id"]:
            messagebox.showwarning("Ошибка", "Нельзя удалить себя")
            return
        if not messagebox.askyesno("Подтверждение", "Удалить сотрудника?"):
            return
        execute("DELETE FROM staff WHERE id=%s", (mid,))
        self._refresh_mgrs()

    # тарифы
    def show_tariffs(self):
        if not self.is_admin:
            return
        self._clear()
        f = self.frame
        ttk.Label(f, text="Тарифы", font=("Arial", 14, "bold")).pack(
            anchor=tk.W, pady=(0, 6))

        left = ttk.LabelFrame(f, text="Текущие тарифы", padding=5)
        left.pack(side=tk.LEFT, fill=tk.BOTH, expand=True, padx=(0, 8))
        self._ttree = ttk.Treeview(
            left, columns=("id", "name", "price", "days", "active"),
            show="headings", height=16)
        for c, t, w in [("id", "ID", 40), ("name", "Название", 140),
                        ("price", "Цена", 80), ("days", "Дней", 60), ("active", "Активен", 70)]:
            self._ttree.heading(c, text=t)
            self._ttree.column(c, width=w)
        self._ttree.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb = ttk.Scrollbar(left, orient=tk.VERTICAL, command=self._ttree.yview)
        self._ttree.configure(yscrollcommand=sb.set)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        bf = ttk.Frame(left)
        bf.pack(fill=tk.X, pady=5)
        ttk.Button(bf, text="Редактировать", command=self._edit_tar).pack(
            side=tk.LEFT, padx=2)
        ttk.Button(bf, text="Удалить", command=self._del_tar).pack(
            side=tk.LEFT, padx=2)

        right = ttk.LabelFrame(f, text="Создать / изменить тариф", padding=10)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._tname = ttk.Entry(right, width=28)
        self._tprice = ttk.Entry(right, width=28)
        self._tdays = ttk.Entry(right, width=28)
        self._tdesc = tk.Text(right, width=28, height=4)
        for i, (lbl, w) in enumerate([
            ("Название *", self._tname), ("Цена *", self._tprice),
            ("Дней *", self._tdays), ("Описание", self._tdesc)
        ]):
            ttk.Label(right, text=lbl).grid(row=i, column=0, sticky=tk.W, pady=4)
            w.grid(row=i, column=1, pady=4)
        self._tactive = tk.BooleanVar(value=True)
        ttk.Label(right, text="Активен").grid(row=4, column=0, sticky=tk.W, pady=4)
        ttk.Checkbutton(right, variable=self._tactive).grid(row=4, column=1, sticky=tk.W, pady=4)
        self._edit_tid = None
        ttk.Button(right, text="Сохранить", command=self._save_tar).grid(
            row=5, column=0, columnspan=2, pady=12)
        self._refresh_tars()

    def _refresh_tars(self):
        self._ttree.delete(*self._ttree.get_children())
        for r in fetchall("SELECT * FROM tariffs ORDER BY price"):
            self._ttree.insert("", tk.END, values=(
                r["id"], r["name"], f"{float(r['price']):.2f}",
                r["duration_days"], "Да" if r["is_active"] else "Нет"))

    def _edit_tar(self):
        sel = self._ttree.selection()
        if not sel:
            return
        tid = self._ttree.item(sel[0])["values"][0]
        t = fetchone("SELECT * FROM tariffs WHERE id=%s", (tid,))
        if t:
            self._edit_tid = t["id"]
            self._tname.delete(0, tk.END)
            self._tname.insert(0, t["name"])
            self._tprice.delete(0, tk.END)
            self._tprice.insert(0, str(float(t["price"])))
            self._tdays.delete(0, tk.END)
            self._tdays.insert(0, str(t["duration_days"]))
            self._tdesc.delete("1.0", tk.END)
            self._tdesc.insert("1.0", t["description"] or "")
            self._tactive.set(bool(t["is_active"]))

    def _save_tar(self):
        name = self._tname.get().strip()
        try:
            price = float(self._tprice.get().replace(",", "."))
            days = int(self._tdays.get())
        except ValueError:
            messagebox.showwarning("Ошибка", "Цена и дни должны быть числами")
            return
        if not name or price < 0 or days <= 0:
            messagebox.showwarning("Ошибка", "Проверьте введённые данные")
            return
        desc = self._tdesc.get("1.0", tk.END).strip()
        active = 1 if self._tactive.get() else 0
        if self._edit_tid:
            execute(
                "UPDATE tariffs SET name=%s, price=%s, duration_days=%s, "
                "description=%s, is_active=%s WHERE id=%s",
                (name, price, days, desc, active, self._edit_tid))
        else:
            execute(
                "INSERT INTO tariffs (name, price, duration_days, description, is_active) "
                "VALUES (%s,%s,%s,%s,%s)",
                (name, price, days, desc, active))
        self._edit_tid = None
        for e in (self._tname, self._tprice, self._tdays):
            e.delete(0, tk.END)
        self._tdesc.delete("1.0", tk.END)
        self._tactive.set(True)
        messagebox.showinfo("Успех", "Тариф сохранён")
        self._refresh_tars()

    def _del_tar(self):
        sel = self._ttree.selection()
        if not sel:
            return
        if not messagebox.askyesno("Подтверждение", "Удалить тариф?"):
            return
        tid = self._ttree.item(sel[0])["values"][0]
        try:
            execute("DELETE FROM tariffs WHERE id=%s", (tid,))
            self._refresh_tars()
        except MySQLError:
            messagebox.showerror(
                "Ошибка",
                "Нельзя удалить тариф: есть связанные подписки (RESTRICT)")

    # отчёты
    def show_reports(self):
        if not self.is_admin:
            return
        self._clear()
        f = self.frame
        ttk.Label(f, text="Формирование отчётов",
                  font=("Arial", 14, "bold")).pack(anchor=tk.W, pady=(0, 8))

        body = ttk.Frame(f)
        body.pack(fill=tk.BOTH, expand=True)

        left = ttk.LabelFrame(body, text="Параметры", padding=12)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 10))

        ttk.Label(left, text="Тип:").pack(anchor=tk.W)
        self._rtype = ttk.Combobox(left, values=[
            "Активные подписки", "Платежи за период", "Клиенты"
        ], state="readonly", width=26)
        self._rtype.set("Активные подписки")
        self._rtype.pack(pady=(0, 8))

        ttk.Label(left, text="С:").pack(anchor=tk.W)
        self._rfrom = ttk.Entry(left, width=14)
        self._rfrom.insert(0, (datetime.now() - timedelta(days=30)).strftime("%Y-%m-%d"))
        self._rfrom.pack(anchor=tk.W, pady=(0, 4))

        ttk.Label(left, text="По:").pack(anchor=tk.W)
        self._rto = ttk.Entry(left, width=14)
        self._rto.insert(0, datetime.now().strftime("%Y-%m-%d"))
        self._rto.pack(anchor=tk.W, pady=(0, 8))

        ttk.Label(left, text="Тариф:").pack(anchor=tk.W)
        self._rtariff = ttk.Combobox(left, state="readonly", width=26)
        tariffs = fetchall("SELECT id, name FROM tariffs ORDER BY price")
        self._rtariff_map = {t["name"]: t["id"] for t in tariffs}
        self._rtariff["values"] = ["Все"] + [t["name"] for t in tariffs]
        self._rtariff.set("Все")
        self._rtariff.pack(pady=(0, 8))

        ttk.Label(left, text="Статус:").pack(anchor=tk.W)
        self._rstatus = ttk.Combobox(
            left, values=["Все", "active", "expired", "cancelled"],
            state="readonly", width=26)
        self._rstatus.set("Все")
        self._rstatus.pack(pady=(0, 12))

        ttk.Button(left, text="Сформировать", command=self._gen_report).pack(
            fill=tk.X, pady=2)
        ttk.Button(left, text="Сохранить в файл", command=self._save_report).pack(
            fill=tk.X, pady=2)

        right = ttk.LabelFrame(body, text="Предпросмотр", padding=5)
        right.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        self._rtext = tk.Text(right, wrap=tk.NONE, font=("Consolas", 10), bg="white")
        sb = ttk.Scrollbar(right, orient=tk.VERTICAL, command=self._rtext.yview)
        self._rtext.configure(yscrollcommand=sb.set)
        self._rtext.pack(side=tk.LEFT, fill=tk.BOTH, expand=True)
        sb.pack(side=tk.RIGHT, fill=tk.Y)
        self._last_report = ""

    def _gen_report(self):
        rtype = self._rtype.get()
        dfrom = self._rfrom.get().strip()
        dto = self._rto.get().strip()
        lines = [
            f"ОТЧЁТ: {rtype}",
            f"Период: {dfrom} - {dto}",
            f"Сформирован: {datetime.now():%Y-%m-%d %H:%M}",
            "=" * 70,
        ]

        tariff_name = self._rtariff.get()
        status_f = self._rstatus.get()
        tariff_id = self._rtariff_map.get(tariff_name) if tariff_name != "Все" else None

        if rtype == "Активные подписки":
            q = """
                SELECT c.full_name, t.name, s.start_date, s.end_date, s.total_price, s.status
                FROM subscriptions s
                JOIN clients c ON c.id = s.client_id
                JOIN tariffs t ON t.id = s.tariff_id
                WHERE 1=1
            """
            params = []
            if status_f == "Все":
                q += " AND s.status = 'active' AND s.end_date >= CURDATE()"
            else:
                q += " AND s.status = %s"
                params.append(status_f)
            if tariff_id is not None:
                q += " AND s.tariff_id = %s"
                params.append(tariff_id)
            q += " ORDER BY s.end_date"
            rows = fetchall(q, params)
            lines += [
                f"{'Клиент':<25} {'Тариф':<15} {'Начало':<12} {'Конец':<12} {'Сумма':>10}",
                "-" * 70,
            ]
            total = 0.0
            for r in rows:
                sd = r["start_date"]
                ed = r["end_date"]
                sd = sd.strftime("%Y-%m-%d") if hasattr(sd, "strftime") else str(sd)[:10]
                ed = ed.strftime("%Y-%m-%d") if hasattr(ed, "strftime") else str(ed)[:10]
                lines.append(
                    f"{r['full_name'][:24]:<25} {r['name'][:14]:<15} "
                    f"{sd:<12} {ed:<12} {float(r['total_price']):>10.2f}"
                )
                total += float(r["total_price"])
            lines += ["-" * 70, f"{'Итого:':<55} {total:>10.2f}"]

        elif rtype == "Платежи за период":
            q = """
                SELECT p.payment_date, c.full_name, t.name, p.amount, p.method
                FROM payments p
                JOIN subscriptions s ON s.id = p.subscription_id
                JOIN clients c ON c.id = s.client_id
                JOIN tariffs t ON t.id = s.tariff_id
                WHERE DATE(p.payment_date) BETWEEN %s AND %s
            """
            params = [dfrom, dto]
            if tariff_id is not None:
                q += " AND s.tariff_id = %s"
                params.append(tariff_id)
            if status_f != "Все":
                q += " AND s.status = %s"
                params.append(status_f)
            q += " ORDER BY p.payment_date"
            rows = fetchall(q, params)
            lines += [
                f"{'Дата':<12} {'Клиент':<22} {'Тариф':<15} {'Сумма':>10} {'Способ':<12}",
                "-" * 70,
            ]
            total = 0.0
            for r in rows:
                pd = r["payment_date"]
                pd = pd.strftime("%Y-%m-%d") if hasattr(pd, "strftime") else str(pd)[:10]
                lines.append(
                    f"{pd:<12} {r['full_name'][:21]:<22} "
                    f"{r['name'][:14]:<15} {float(r['amount']):>10.2f} {(r['method'] or ''):<12}"
                )
                total += float(r["amount"])
            lines += ["-" * 70, f"{'Итого:':<50} {total:>10.2f}"]

        else: 
            rows = fetchall("""
                SELECT c.id, c.full_name, c.phone,
                    (SELECT COUNT(*) FROM subscriptions s
                     WHERE s.client_id = c.id) AS sc,
                    (SELECT COALESCE(SUM(p.amount), 0)
                     FROM payments p
                     JOIN subscriptions s ON s.id = p.subscription_id
                     WHERE s.client_id = c.id) AS paid
                FROM clients c
                ORDER BY c.full_name
            """)
            lines += [
                f"{'ID':<5} {'ФИО':<25} {'Телефон':<14} {'Подписок':>8} {'Оплачено':>12}",
                "-" * 70,
            ]
            for r in rows:
                lines.append(
                    f"{r['id']:<5} {r['full_name'][:24]:<25} "
                    f"{(r['phone'] or '')[:13]:<14} {r['sc']:>8} "
                    f"{float(r['paid']):>12.2f}"
                )

        self._last_report = "\n".join(lines)
        self._rtext.delete("1.0", tk.END)
        self._rtext.insert("1.0", self._last_report)

    def _save_report(self):
        if not self._last_report:
            messagebox.showinfo("Инфо", "Сначала сформируйте отчёт")
            return
        name = f"report_{datetime.now():%Y%m%d_%H%M%S}.txt"
        path = Path(__file__).with_name(name)
        path.write_text(self._last_report, encoding="utf-8")
        messagebox.showinfo("Сохранено", f"Файл:\n{path}")

# главное
if __name__ == "__main__":
    try:
        init_db()
    except Exception as e:
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(
            "Ошибка подключения к MySQL",
            f"{e}\n\nПроверьте DB_CONFIG в начале файла:\n"
            f"  host={DB_CONFIG['host']}\n"
            f"  user={DB_CONFIG['user']}\n"
            f"  database={DB_CONFIG['database']}\n\n"
            "Убедитесь, что MySQL запущен и доступен."
        )
        raise SystemExit(1)

    root = tk.Tk()
    LoginWindow(root)
    root.mainloop()
