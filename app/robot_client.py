"""Área do Cliente dos robôs + planos editáveis no Master.

Cliente entra pelo login já existente da Área do Cliente (telefone + código)
e só enxerga os robôs dele (robot_ownership). Sem terminal, sem Master,
sem outros clientes. Plano mensal com limites de robôs ativos e grupos
+ Shelby Coins (coins) só para extras, pacotes e consumo editáveis no Master.

Compra/renovação: Pix automático (Asaas) ainda não foi criado/testado.
O cliente pede a renovação aqui, o Master confere e libera manualmente.
Nada aqui afirma pagamento automático funcionando.
"""
import hashlib
import json
import re
import time

from fastapi import Depends, HTTPException, Request
from pydantic import BaseModel, Field

from .db import audit, db, setting
from .security import decrypt, encrypt
from . import robots as R

SCHEMA = """
CREATE TABLE IF NOT EXISTS robot_plans(id INTEGER PRIMARY KEY, slug TEXT UNIQUE, name TEXT,
 price_launch INTEGER DEFAULT 0, price_base INTEGER DEFAULT 0, max_robots INTEGER DEFAULT 1,
 max_groups INTEGER DEFAULT 3, forwarding INTEGER DEFAULT 0, active INTEGER DEFAULT 1,
 sort INTEGER DEFAULT 0, updated REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS robot_subscriptions(id INTEGER PRIMARY KEY,
 customer_id INTEGER UNIQUE REFERENCES customers(id), plan_id INTEGER REFERENCES robot_plans(id),
 status TEXT DEFAULT 'pending', starts_at REAL DEFAULT 0, expires_at REAL DEFAULT 0,
 created REAL DEFAULT 0, updated REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS robot_ownership(account_id INTEGER PRIMARY KEY REFERENCES service_accounts(id),
 customer_id INTEGER REFERENCES customers(id), created REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS robot_requests(id INTEGER PRIMARY KEY,
 customer_id INTEGER REFERENCES customers(id), plan_id INTEGER REFERENCES robot_plans(id),
 amount INTEGER DEFAULT 0, status TEXT DEFAULT 'pending', created REAL DEFAULT 0,
 decided REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS robot_credit_packs(id INTEGER PRIMARY KEY, coins INTEGER DEFAULT 0,
 price INTEGER DEFAULT 0, active INTEGER DEFAULT 1, sort INTEGER DEFAULT 0, updated REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS robot_credit_config(id INTEGER PRIMARY KEY CHECK(id=1),
 groups_cost INTEGER DEFAULT 5, groups_amount INTEGER DEFAULT 2,
 robot_cost INTEGER DEFAULT 10, forwarding_cost INTEGER DEFAULT 10, updated REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS robot_credits(customer_id INTEGER PRIMARY KEY REFERENCES customers(id),
 balance INTEGER DEFAULT 0, updated REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS robot_credit_ledger(id INTEGER PRIMARY KEY,
 customer_id INTEGER REFERENCES customers(id), delta INTEGER DEFAULT 0, reason TEXT DEFAULT '',
 created REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS robot_banners(id INTEGER PRIMARY KEY, title TEXT DEFAULT '',
 text TEXT DEFAULT '', cta_label TEXT DEFAULT '', cta_section TEXT DEFAULT '',
 active INTEGER DEFAULT 1, sort INTEGER DEFAULT 0, updated REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS robot_notices(id INTEGER PRIMARY KEY,
 customer_id INTEGER REFERENCES customers(id), title TEXT DEFAULT '', text TEXT DEFAULT '',
 active INTEGER DEFAULT 1, created REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS robot_notice_reads(customer_id INTEGER, notice_id INTEGER,
 read_at REAL DEFAULT 0, PRIMARY KEY(customer_id,notice_id));
CREATE TABLE IF NOT EXISTS robot_client_profile(customer_id INTEGER PRIMARY KEY
 REFERENCES customers(id), display_name TEXT DEFAULT '', theme TEXT DEFAULT 'dark',
 updated REAL DEFAULT 0);
CREATE TABLE IF NOT EXISTS robot_extras(customer_id INTEGER REFERENCES customers(id),
 kind TEXT, expires_at REAL DEFAULT 0, updated REAL DEFAULT 0, PRIMARY KEY(customer_id,kind));
"""

SEED = [
    # slug, nome, lançamento, base, robôs, grupos, encaminhamento, ordem
    ("essencial", "Essencial", 3499, 4990, 1, 3, 0, 1),
    ("profissional", "Profissional", 5990, 8990, 2, 5, 0, 2),
    ("completo", "Completo", 9990, 14990, 3, 10, 1, 3),
]


MIN_CREDIT_PURCHASE = 250  # compra mínima de Shelby Coins
CREDIT_PACK_SEED = [(250, 2990, 1), (500, 5990, 2), (1000, 11990, 3)]


def upgrade(c):
    c.executescript(SCHEMA)
    cols = {r[1] for r in c.execute("PRAGMA table_info(robot_requests)")}
    for col, ddl in (("kind", "TEXT DEFAULT 'plan'"), ("pack_id", "INTEGER"),
                     ("coins", "INTEGER DEFAULT 0"),
                     ("buyer_name", "TEXT DEFAULT ''"),
                     ("buyer_email", "TEXT DEFAULT ''"),
                     ("buyer_phone", "TEXT DEFAULT ''"),
                     ("source", "TEXT DEFAULT ''"),
                     ("account_email_queued", "INTEGER DEFAULT 0")):
        if col not in cols:
            c.execute(f"ALTER TABLE robot_requests ADD COLUMN {col} {ddl}")
    if not c.execute("SELECT 1 FROM robot_credit_packs LIMIT 1").fetchone():
        for coins, price, sort in CREDIT_PACK_SEED:
            c.execute("INSERT INTO robot_credit_packs(coins,price,active,sort,updated) "
                      "VALUES(?,?,1,?,?)", (coins, price, sort, time.time()))
    # Compra mínima de 250 Shelby Coins: pacotes antigos menores sobem para
    # a faixa mínima (250, 500, 1000...), mantendo preço e ordem editáveis.
    small = c.execute("SELECT id FROM robot_credit_packs WHERE coins<? "
                      "ORDER BY sort,id", (MIN_CREDIT_PURCHASE,)).fetchall()
    for i, row in enumerate(small):
        c.execute("UPDATE robot_credit_packs SET coins=?,updated=? WHERE id=?",
                  (MIN_CREDIT_PURCHASE * (i + 1), time.time(), row[0]))
    c.execute("INSERT OR IGNORE INTO robot_credit_config(id,updated) VALUES(1,?)",
              (time.time(),))
    if not c.execute("SELECT 1 FROM robot_banners LIMIT 1").fetchone():
        for title, text, cta, section, sort in (
                ("Robôs para grupos", "Proteção, boas-vindas e interações nos seus grupos.",
                 "Ver meu robô", "robo", 1),
                ("Plano mensal + Shelby Coins", "Mensalidade com limites claros e Shelby Coins só para extras.",
                 "Ver Shelby Coins", "creditos", 2),
                ("Suporte Shelby", "Precisou, chama a equipe pelo Suporte da sua área.",
                 "Abrir suporte", "suporte", 3)):
            c.execute("INSERT INTO robot_banners(title,text,cta_label,cta_section,active,sort,updated) "
                      "VALUES(?,?,?,?,1,?,?)", (title, text, cta, section, sort, time.time()))
    if not c.execute("SELECT 1 FROM robot_plans LIMIT 1").fetchone():
        for slug, name, launch, base, max_r, max_g, fwd, sort in SEED:
            c.execute(
                "INSERT OR IGNORE INTO robot_plans(slug,name,price_launch,price_base,"
                "max_robots,max_groups,forwarding,active,sort,updated) VALUES(?,?,?,?,?,?,?,1,?,?)",
                (slug, name, launch, base, max_r, max_g, fwd, sort, time.time()))


def _tables(c):
    return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}


def plan_public(row):
    d = dict(row)
    d["forwarding"] = bool(d.get("forwarding"))
    d["active"] = bool(d.get("active"))
    return d


def plans(c, only_active=False):
    q = "SELECT * FROM robot_plans" + (" WHERE active=1" if only_active else "") + " ORDER BY sort,id"
    return [plan_public(r) for r in c.execute(q)]


def credit_packs(c, only_active=False):
    # only_active = vitrine do cliente/pública: nunca mostra pacote abaixo
    # da compra mínima de 250 Shelby Coins.
    q = ("SELECT * FROM robot_credit_packs WHERE active=1 AND coins>=? ORDER BY sort,id"
         if only_active else "SELECT * FROM robot_credit_packs ORDER BY sort,id")
    rows = c.execute(q, (MIN_CREDIT_PURCHASE,)) if only_active else c.execute(q)
    return [{**dict(r), "active": bool(r["active"])} for r in rows]


def credit_costs(c):
    row = c.execute("SELECT * FROM robot_credit_config WHERE id=1").fetchone()
    return dict(row) if row else {"groups_cost": 5, "groups_amount": 2,
                                  "robot_cost": 10, "forwarding_cost": 10}


def credit_balance(c, customer_id):
    row = c.execute("SELECT balance FROM robot_credits WHERE customer_id=?",
                    (customer_id,)).fetchone()
    return int(row[0]) if row else 0


def credit_move(c, customer_id, delta, reason):
    balance = credit_balance(c, customer_id) + int(delta)
    if balance < 0:
        raise HTTPException(409, "Saldo de Shelby Coins insuficiente para este extra.")
    c.execute("INSERT INTO robot_credits(customer_id,balance,updated) VALUES(?,?,?) "
              "ON CONFLICT(customer_id) DO UPDATE SET balance=excluded.balance,updated=excluded.updated",
              (customer_id, balance, time.time()))
    c.execute("INSERT INTO robot_credit_ledger(customer_id,delta,reason,created) VALUES(?,?,?,?)",
              (customer_id, int(delta), reason, time.time()))
    return balance


def extras(c, customer_id):
    now = time.time()
    return {r["kind"]: r["expires_at"] for r in c.execute(
        "SELECT kind,expires_at FROM robot_extras WHERE customer_id=? AND expires_at>?",
        (customer_id, now))}


def banners(c, only_active=False):
    q = "SELECT * FROM robot_banners" + (" WHERE active=1" if only_active else "") + " ORDER BY sort,id"
    return [{**dict(r), "active": bool(r["active"])} for r in c.execute(q)]


def notices_for(c, customer_id):
    rows = c.execute(
        "SELECT n.*, (SELECT read_at FROM robot_notice_reads r WHERE r.customer_id=? "
        "AND r.notice_id=n.id) read_at FROM robot_notices n WHERE n.active=1 "
        "AND (n.customer_id IS NULL OR n.customer_id=?) ORDER BY n.id DESC LIMIT 50",
        (customer_id, customer_id))
    return [{**dict(r), "read": bool(r["read_at"])} for r in rows]


def client_profile(c, customer_id, fallback_name=""):
    row = c.execute("SELECT * FROM robot_client_profile WHERE customer_id=?",
                    (customer_id,)).fetchone()
    if row:
        return {"display_name": row["display_name"] or fallback_name,
                "theme": row["theme"] if row["theme"] in ("dark", "light") else "dark"}
    return {"display_name": fallback_name, "theme": "dark"}


def _pause_owned(c, customer_id, reason):
    """Pausa os robôs do cliente guardando o estado anterior p/ voltar ao renovar."""
    for row in c.execute(
            "SELECT account_id FROM robot_ownership WHERE customer_id=?", (customer_id,)):
        cfg = R.config_of(c, row["account_id"])
        settings = dict(cfg.get("settings") or {})
        if settings.get("subscription_suspended"):
            continue
        settings["subscription_suspended"] = True
        settings["pre_suspension_state"] = cfg["state"]
        c.execute(
            "INSERT INTO robot_configs(account_id,profile,state,settings,updated) VALUES(?,?,?,?,?) "
            "ON CONFLICT(account_id) DO UPDATE SET state='paused',settings=excluded.settings,updated=excluded.updated",
            (row["account_id"], cfg["profile"], "paused", json.dumps(settings), time.time()))
        R.log_robot(c, row["account_id"], reason, "warn")


def _restore_owned(c, customer_id):
    for row in c.execute(
            "SELECT account_id FROM robot_ownership WHERE customer_id=?", (customer_id,)):
        cfg = R.config_of(c, row["account_id"])
        settings = dict(cfg.get("settings") or {})
        if not settings.pop("subscription_suspended", None):
            continue
        prev = settings.pop("pre_suspension_state", "running")
        state = prev if prev in ("running", "paused", "stopped") else "running"
        c.execute(
            "UPDATE robot_configs SET state=?,settings=?,updated=? WHERE account_id=?",
            (state, json.dumps(settings), time.time(), row["account_id"]))
        R.log_robot(c, row["account_id"], "Plano liberado: robô voltou como estava.", "ok")


def subscription(c, customer_id):
    """Assinatura atual já sincronizada: venceu, pausa sozinho mantendo a configuração."""
    if "robot_subscriptions" not in _tables(c):
        return None
    row = c.execute(
        "SELECT s.*,p.name plan_name,p.price_launch,p.price_base,p.max_robots,p.max_groups,"
        "p.forwarding,p.active plan_active FROM robot_subscriptions s "
        "LEFT JOIN robot_plans p ON p.id=s.plan_id WHERE s.customer_id=?",
        (customer_id,)).fetchone()
    if not row:
        return None
    sub = dict(row)
    if sub["status"] == "active" and sub["expires_at"] and sub["expires_at"] < time.time():
        c.execute("UPDATE robot_subscriptions SET status='expired',updated=? WHERE id=?",
                  (time.time(), sub["id"]))
        _pause_owned(c, customer_id, "Plano vencido: robô pausado, configuração guardada. Renove para voltar.")
        sub["status"] = "expired"
    sub["forwarding"] = bool(sub.get("forwarding"))
    costs = credit_costs(c)
    ex = extras(c, customer_id)
    sub["extras"] = ex
    sub["max_groups_eff"] = int(sub.get("max_groups") or 0) + (
        int(costs["groups_amount"]) if "groups" in ex else 0)
    sub["max_robots_eff"] = int(sub.get("max_robots") or 0) + (1 if "robots" in ex else 0)
    sub["forwarding_eff"] = bool(sub["forwarding"] or "forwarding" in ex)
    sub["credits"] = credit_balance(c, customer_id)
    sub["days_left"] = max(0, int((sub["expires_at"] - time.time()) // 86400)) if sub["expires_at"] else 0
    return sub


def subscription_allows(c, account_id):
    """Worker: robô de cliente só atua com assinatura ativa. Robô do Master, sempre."""
    if "robot_ownership" not in _tables(c):
        return True
    owner = c.execute("SELECT customer_id FROM robot_ownership WHERE account_id=?",
                      (account_id,)).fetchone()
    if not owner:
        return True
    sub = subscription(c, owner["customer_id"])
    return bool(sub and sub["status"] == "active")


def owned_ids(c, customer_id):
    return [r["account_id"] for r in c.execute(
        "SELECT account_id FROM robot_ownership WHERE customer_id=? ORDER BY account_id",
        (customer_id,))]


def require_active(c, customer_id):
    sub = subscription(c, customer_id)
    if not sub:
        raise HTTPException(403, "Você ainda não tem plano de robô ativo. Peça a liberação em Renovar.")
    if sub["status"] == "expired":
        raise HTTPException(403, "Seu plano venceu e o robô foi pausado. Renove para voltar a usar.")
    if sub["status"] != "active":
        raise HTTPException(403, "Seu plano está suspenso. Fale com a equipe em Suporte.")
    return sub


def own_robot(c, customer_id, account_id):
    row = c.execute(
        "SELECT sa.* FROM service_accounts sa JOIN robot_ownership o ON o.account_id=sa.id "
        "WHERE sa.id=? AND sa.purpose='robots' AND o.customer_id=?",
        (account_id, customer_id)).fetchone()
    if not row:
        raise HTTPException(404, "Robô não encontrado na sua conta.")
    return dict(row)


def client_public(c, row):
    """Visão do cliente: sem terminal/logs, sem segredo, sem dado de outro cliente."""
    data = R._public(c, row)
    data.pop("logs", None)
    cfg = data.get("config") or {}
    cfg.pop("commands", None)
    data["config"] = cfg
    return data


def groups_used(c, customer_id):
    ids = owned_ids(c, customer_id)
    if not ids:
        return 0
    marks = ",".join("?" * len(ids))
    return c.execute(
        f"SELECT count(*) FROM robot_groups WHERE protected=1 AND account_id IN ({marks})",
        ids).fetchone()[0]


class PlanEdit(BaseModel):
    name: str = Field(min_length=2, max_length=60)
    price_launch: int = Field(ge=0, le=10000000)
    price_base: int = Field(ge=0, le=10000000)
    max_robots: int = Field(ge=1, le=20)
    max_groups: int = Field(ge=1, le=500)
    forwarding: bool = False
    active: bool = True


class CreditPackEdit(BaseModel):
    coins: int = Field(ge=MIN_CREDIT_PURCHASE, le=100000)
    price: int = Field(ge=0, le=10000000)
    active: bool = True


class CreditCostsEdit(BaseModel):
    groups_cost: int = Field(ge=0, le=100000)
    groups_amount: int = Field(ge=1, le=500)
    robot_cost: int = Field(ge=0, le=100000)
    forwarding_cost: int = Field(ge=0, le=100000)


class BannerEdit(BaseModel):
    title: str = Field(min_length=2, max_length=90)
    text: str = Field(default="", max_length=240)
    cta_label: str = Field(default="", max_length=40)
    cta_section: str = Field(default="", max_length=30)
    active: bool = True


class NoticeEdit(BaseModel):
    customer_id: int | None = None
    title: str = Field(min_length=2, max_length=90)
    text: str = Field(default="", max_length=600)


class SubscriptionEdit(BaseModel):
    customer_id: int | None = None
    name: str = Field(default="", max_length=80)
    phone: str = Field(default="", max_length=20)
    plan_id: int
    days: int = Field(default=30, ge=1, le=3650)
    action: str = Field(default="activate", pattern="^(activate|suspend)$")


def register(app, require_admin):
    from .client_area import COOKIE, enabled, session_customer

    def require_client(request: Request):
        with db() as c:
            if not enabled(c):
                raise HTTPException(404, "Área do Cliente desativada")
            customer = session_customer(c, request.cookies.get(COOKIE, ""))
        if not customer:
            raise HTTPException(401, "Entre com seu telefone para continuar.")
        return dict(customer)

    # ---------------------------------------------------------- Master
    @app.get("/api/robot-plans")
    def master_plans(s=Depends(require_admin)):
        with db() as c:
            upgrade(c)
            subs = []
            for r in c.execute(
                    "SELECT cu.id customer_id,cu.name,cu.phone FROM customers cu "
                    "WHERE coalesce(cu.archived,0)=0 ORDER BY cu.name LIMIT 500"):
                sub = subscription(c, r["customer_id"])
                subs.append({"customer_id": r["customer_id"], "name": r["name"],
                             "phone": r["phone"] or "", "subscription": sub,
                             "robots": owned_ids(c, r["customer_id"]),
                             "credits": credit_balance(c, r["customer_id"]),
                             "groups_used": groups_used(c, r["customer_id"])})
            robots = []
            for r in c.execute("SELECT id,name,channel FROM service_accounts WHERE purpose='robots' ORDER BY id"):
                owner = c.execute("SELECT customer_id FROM robot_ownership WHERE account_id=?",
                                  (r["id"],)).fetchone()
                robots.append({**dict(r), "customer_id": owner["customer_id"] if owner else None})
            requests = [dict(r) for r in c.execute(
                "SELECT q.*,coalesce(nullif(cu.name,''),q.buyer_name) customer_name,"
                "coalesce(nullif(cu.phone,''),q.buyer_phone) phone,"
                "coalesce(nullif(cu.email,''),q.buyer_email) email,p.name plan_name FROM robot_requests q "
                "LEFT JOIN customers cu ON cu.id=q.customer_id LEFT JOIN robot_plans p ON p.id=q.plan_id "
                "ORDER BY q.status='pending' DESC,q.id DESC LIMIT 100")]
            return {"plans": plans(c), "customers": subs, "robots": robots,
                    "requests": requests, "credit_packs": credit_packs(c),
                    "credit_costs": credit_costs(c), "banners": banners(c),
                    "notices": [dict(r) for r in c.execute(
                        "SELECT n.*,cu.name customer_name FROM robot_notices n "
                        "LEFT JOIN customers cu ON cu.id=n.customer_id "
                        "ORDER BY n.id DESC LIMIT 50")]}

    @app.post("/api/robot-plans")
    def master_plan_create(body: PlanEdit, s=Depends(require_admin)):
        with db() as c:
            upgrade(c)
            slug = re.sub(r"[^a-z0-9]+", "-", body.name.lower()).strip("-") or "plano"
            base_slug, n = slug, 2
            while c.execute("SELECT 1 FROM robot_plans WHERE slug=?", (slug,)).fetchone():
                slug = f"{base_slug}-{n}"; n += 1
            sort = (c.execute("SELECT coalesce(max(sort),0) FROM robot_plans").fetchone()[0] or 0) + 1
            pid = c.execute(
                "INSERT INTO robot_plans(slug,name,price_launch,price_base,max_robots,max_groups,"
                "forwarding,active,sort,updated) VALUES(?,?,?,?,?,?,?,?,?,?)",
                (slug, body.name.strip(), body.price_launch, body.price_base, body.max_robots,
                 body.max_groups, int(body.forwarding), int(body.active), sort, time.time())).lastrowid
            audit(c, str(s["admin_id"]), "robot_plan_created", pid)
            return {"ok": True, "plan": plan_public(c.execute(
                "SELECT * FROM robot_plans WHERE id=?", (pid,)).fetchone())}

    @app.put("/api/robot-plans/{plan_id}")
    def master_plan_edit(plan_id: int, body: PlanEdit, s=Depends(require_admin)):
        with db() as c:
            upgrade(c)
            if not c.execute("SELECT 1 FROM robot_plans WHERE id=?", (plan_id,)).fetchone():
                raise HTTPException(404, "Plano não encontrado")
            c.execute(
                "UPDATE robot_plans SET name=?,price_launch=?,price_base=?,max_robots=?,"
                "max_groups=?,forwarding=?,active=?,updated=? WHERE id=?",
                (body.name.strip(), body.price_launch, body.price_base, body.max_robots,
                 body.max_groups, int(body.forwarding), int(body.active), time.time(), plan_id))
            audit(c, str(s["admin_id"]), "robot_plan_updated", plan_id)
            return {"ok": True, "plan": plan_public(c.execute(
                "SELECT * FROM robot_plans WHERE id=?", (plan_id,)).fetchone())}

    @app.post("/api/robot-credit-packs")
    def master_pack_create(body: CreditPackEdit, s=Depends(require_admin)):
        with db() as c:
            upgrade(c)
            sort = (c.execute("SELECT coalesce(max(sort),0) FROM robot_credit_packs").fetchone()[0] or 0) + 1
            pid = c.execute("INSERT INTO robot_credit_packs(coins,price,active,sort,updated) "
                            "VALUES(?,?,?,?,?)", (body.coins, body.price, int(body.active),
                                                  sort, time.time())).lastrowid
            audit(c, str(s["admin_id"]), "robot_credit_pack_created", pid)
            return {"ok": True, "pack": credit_packs(c)[-1]}

    @app.put("/api/robot-credit-packs/{pack_id}")
    def master_pack_edit(pack_id: int, body: CreditPackEdit, s=Depends(require_admin)):
        with db() as c:
            upgrade(c)
            if not c.execute("SELECT 1 FROM robot_credit_packs WHERE id=?", (pack_id,)).fetchone():
                raise HTTPException(404, "Pacote não encontrado")
            c.execute("UPDATE robot_credit_packs SET coins=?,price=?,active=?,updated=? WHERE id=?",
                      (body.coins, body.price, int(body.active), time.time(), pack_id))
            audit(c, str(s["admin_id"]), "robot_credit_pack_updated", pack_id)
            return {"ok": True, "credit_packs": credit_packs(c)}

    @app.put("/api/robot-credit-costs")
    def master_costs_edit(body: CreditCostsEdit, s=Depends(require_admin)):
        with db() as c:
            upgrade(c)
            c.execute("UPDATE robot_credit_config SET groups_cost=?,groups_amount=?,"
                      "robot_cost=?,forwarding_cost=?,updated=? WHERE id=1",
                      (body.groups_cost, body.groups_amount, body.robot_cost,
                       body.forwarding_cost, time.time()))
            audit(c, str(s["admin_id"]), "robot_credit_costs_updated", 1)
            return {"ok": True, "credit_costs": credit_costs(c)}

    @app.post("/api/robot-credits/{customer_id}/adjust")
    def master_credit_adjust(customer_id: int, body: dict, s=Depends(require_admin)):
        with db() as c:
            upgrade(c)
            if not c.execute("SELECT 1 FROM customers WHERE id=?", (customer_id,)).fetchone():
                raise HTTPException(404, "Cliente não encontrado")
            balance = credit_move(c, customer_id, int(body.get("delta") or 0),
                                  "Ajuste manual do Master")
            audit(c, str(s["admin_id"]), "robot_credit_adjust", f"{customer_id}:{body.get('delta')}")
            return {"ok": True, "credits": balance}

    @app.post("/api/robot-banners")
    def master_banner_create(body: BannerEdit, s=Depends(require_admin)):
        with db() as c:
            upgrade(c)
            sort = (c.execute("SELECT coalesce(max(sort),0) FROM robot_banners").fetchone()[0] or 0) + 1
            bid = c.execute("INSERT INTO robot_banners(title,text,cta_label,cta_section,active,sort,updated) "
                            "VALUES(?,?,?,?,?,?,?)", (body.title.strip(), body.text.strip(),
                            body.cta_label.strip(), body.cta_section.strip(),
                            int(body.active), sort, time.time())).lastrowid
            audit(c, str(s["admin_id"]), "robot_banner_created", bid)
            return {"ok": True, "banners": banners(c)}

    @app.put("/api/robot-banners/{banner_id}")
    def master_banner_edit(banner_id: int, body: BannerEdit, s=Depends(require_admin)):
        with db() as c:
            upgrade(c)
            if not c.execute("SELECT 1 FROM robot_banners WHERE id=?", (banner_id,)).fetchone():
                raise HTTPException(404, "Banner não encontrado")
            c.execute("UPDATE robot_banners SET title=?,text=?,cta_label=?,cta_section=?,active=?,updated=? "
                      "WHERE id=?", (body.title.strip(), body.text.strip(), body.cta_label.strip(),
                                     body.cta_section.strip(), int(body.active), time.time(), banner_id))
            audit(c, str(s["admin_id"]), "robot_banner_updated", banner_id)
            return {"ok": True, "banners": banners(c)}

    @app.post("/api/robot-notices")
    def master_notice_create(body: NoticeEdit, s=Depends(require_admin)):
        with db() as c:
            upgrade(c)
            if body.customer_id and not c.execute(
                    "SELECT 1 FROM customers WHERE id=?", (body.customer_id,)).fetchone():
                raise HTTPException(404, "Cliente não encontrado")
            nid = c.execute("INSERT INTO robot_notices(customer_id,title,text,active,created) "
                            "VALUES(?,?,?,1,?)", (body.customer_id, body.title.strip(),
                                                   body.text.strip(), time.time())).lastrowid
            audit(c, str(s["admin_id"]), "robot_notice_created", nid)
            return {"ok": True, "notice": nid}

    @app.post("/api/robot-notices/{notice_id}/off")
    def master_notice_off(notice_id: int, s=Depends(require_admin)):
        with db() as c:
            upgrade(c)
            c.execute("UPDATE robot_notices SET active=0 WHERE id=?", (notice_id,))
            audit(c, str(s["admin_id"]), "robot_notice_off", notice_id)
            return {"ok": True}

    def activate(c, customer_id, plan_id, days):
        now = time.time()
        current = subscription(c, customer_id)
        base = max(now, current["expires_at"]) if current and current["status"] == "active" else now
        expires = base + days * 86400
        c.execute(
            "INSERT INTO robot_subscriptions(customer_id,plan_id,status,starts_at,expires_at,created,updated) "
            "VALUES(?,?,'active',?,?,?,?) ON CONFLICT(customer_id) DO UPDATE SET plan_id=excluded.plan_id,"
            "status='active',expires_at=excluded.expires_at,updated=excluded.updated",
            (customer_id, plan_id, now, expires, now, now))
        c.execute("UPDATE customers SET ever_client=1 WHERE id=?", (customer_id,))
        _restore_owned(c, customer_id)
        return subscription(c, customer_id)

    @app.post("/api/robot-subscriptions")
    def master_subscription(body: SubscriptionEdit, s=Depends(require_admin)):
        with db() as c:
            upgrade(c)
            if not c.execute("SELECT 1 FROM robot_plans WHERE id=?", (body.plan_id,)).fetchone():
                raise HTTPException(404, "Plano não encontrado")
            customer_id = body.customer_id
            if not customer_id:
                phone = re.sub(r"\D", "", body.phone)
                if len(phone) in (10, 11):
                    phone = "55" + phone
                if not body.name.strip() or not re.fullmatch(r"[1-9]\d{11,14}", phone):
                    raise HTTPException(422, "Escolha o cliente ou informe nome e telefone com DDD.")
                row = c.execute("SELECT id FROM customers WHERE phone=?", (phone,)).fetchone()
                customer_id = row["id"] if row else c.execute(
                    "INSERT INTO customers(phone,name,ever_client) VALUES(?,?,1)",
                    (phone, body.name.strip())).lastrowid
            if not c.execute("SELECT 1 FROM customers WHERE id=?", (customer_id,)).fetchone():
                raise HTTPException(404, "Cliente não encontrado")
            if body.action == "suspend":
                c.execute("UPDATE robot_subscriptions SET status='suspended',updated=? WHERE customer_id=?",
                          (time.time(), customer_id))
                _pause_owned(c, customer_id, "Plano suspenso pela equipe: robô pausado, configuração guardada.")
                sub = subscription(c, customer_id)
            else:
                sub = activate(c, customer_id, body.plan_id, body.days)
            audit(c, str(s["admin_id"]), "robot_subscription_" + body.action, customer_id)
            return {"ok": True, "customer_id": customer_id, "subscription": sub}

    @app.post("/api/robot-subscriptions/{customer_id}/assign")
    def master_assign(customer_id: int, body: dict, s=Depends(require_admin)):
        account_id = int(body.get("account_id") or 0)
        with db() as c:
            upgrade(c)
            if not c.execute("SELECT 1 FROM customers WHERE id=?", (customer_id,)).fetchone():
                raise HTTPException(404, "Cliente não encontrado")
            R._robot(c, account_id)
            if body.get("assign", True):
                c.execute(
                    "INSERT INTO robot_ownership(account_id,customer_id,created) VALUES(?,?,?) "
                    "ON CONFLICT(account_id) DO UPDATE SET customer_id=excluded.customer_id",
                    (account_id, customer_id, time.time()))
            else:
                c.execute("DELETE FROM robot_ownership WHERE account_id=? AND customer_id=?",
                          (account_id, customer_id))
            audit(c, str(s["admin_id"]), "robot_assign", f"{account_id}:{customer_id}")
            return {"ok": True, "robots": owned_ids(c, customer_id)}

    @app.post("/api/robot-requests/{request_id}/decide")
    def master_decide(request_id: int, body: dict, s=Depends(require_admin)):
        from .client_area import (ClientError, ensure_customer_account,
                                  issue_account_access_email)
        result = None
        with db() as c:
            upgrade(c)
            req = c.execute("SELECT * FROM robot_requests WHERE id=? AND status='pending'",
                            (request_id,)).fetchone()
            if not req:
                raise HTTPException(404, "Pedido não encontrado ou já decidido")
            approve = bool(body.get("approve"))
            days = max(1, min(3650, int(body.get("days") or 30)))
            customer_id = req["customer_id"]
            account_created = False
            if approve and not customer_id:
                # Conta só nasce agora: pagamento conferido e liberado no Master.
                try:
                    customer, account_created = ensure_customer_account(
                        c, req["buyer_name"], req["buyer_email"], req["buyer_phone"])
                except ClientError as exc:
                    raise HTTPException(exc.status, exc.detail)
                customer_id = customer["id"]
            c.execute("UPDATE robot_requests SET status=?,decided=?,customer_id=? WHERE id=?",
                      ("approved" if approve else "cancelled", time.time(), customer_id, request_id))
            sub, balance, email_queued = None, None, False
            if approve and (req["kind"] or "plan") == "credits":
                balance = credit_move(c, customer_id, int(req["coins"] or 0),
                                      "Compra de Shelby Coins liberada pelo Master")
            elif approve:
                sub = activate(c, customer_id, req["plan_id"], days)
            if approve and customer_id:
                customer = c.execute("SELECT * FROM customers WHERE id=?", (customer_id,)).fetchone()
                email_queued = issue_account_access_email(
                    c, customer, f"robot-request:{request_id}:account-access")
                c.execute("UPDATE robot_requests SET account_email_queued=? WHERE id=?",
                          (int(email_queued), request_id))
            audit(c, str(s["admin_id"]), "robot_request_" + ("approved" if approve else "cancelled"), request_id)
            result = {"ok": True, "subscription": sub, "credits": balance,
                      "customer_id": customer_id, "account_created": account_created,
                      "account_email_queued": email_queued}
        if result and result["account_email_queued"]:
            try:
                from .email_smtp import process_outbox
                process_outbox(5)
            except Exception:
                pass  # fica na fila; housekeeping tenta de novo
        return result

    # ---------------------------------------------------------- Cliente
    @app.get("/api/cliente/planos-robos")
    def public_robot_plans():
        with db() as c:
            upgrade(c)
            return {"plans": plans(c, only_active=True),
                    "credit_packs": credit_packs(c, only_active=True),
                    "payment_note": "Escolha o plano e informe nome, e-mail e telefone. O Pix automático ainda não está ligado: após a confirmação do pagamento pela equipe, sua conta é criada automaticamente e o acesso chega no seu e-mail."}

    @app.post("/api/cliente/assinar")
    def public_checkout(body: dict, request: Request):
        """Compra pública sem criar conta antes.

        Guarda só o pedido pendente com nome/e-mail/telefone. A conta do
        cliente é criada na liberação do Master (ou, no futuro, no webhook
        do Pix automático chamando a mesma decisão).
        """
        from .client_area import normalize_email, normalize_phone
        from .notifications import notify
        if body.get("website"):
            raise HTTPException(400, "Não foi possível enviar o pedido.")
        try:
            plan_id = int(body.get("plan_id"))
        except (TypeError, ValueError):
            raise HTTPException(400, "Escolha um plano.")
        name = re.sub(r"\s+", " ", str(body.get("name") or "")).strip()[:100]
        email = normalize_email(body.get("email"))
        phone = normalize_phone(body.get("phone"))
        if len(name) < 2:
            raise HTTPException(400, "Informe seu nome completo.")
        if not email:
            raise HTTPException(400, "Informe um e-mail válido. É nele que o acesso chega.")
        if not phone:
            raise HTTPException(400, "Informe o telefone/WhatsApp com DDD.")
        ip = (request.client.host if request.client else "")[:64]
        with db() as c:
            upgrade(c)
            if not enabled(c):
                raise HTTPException(404, "Área do Cliente desativada")
            plan = c.execute("SELECT * FROM robot_plans WHERE id=? AND active=1", (plan_id,)).fetchone()
            amount = int((plan["price_launch"] or plan["price_base"]) if plan else 0)
            if not plan or amount <= 0:
                raise HTTPException(404, "Plano indisponível para assinatura.")
            now = time.time()
            for key, limit in ((f"checkout-ip|{ip}", 10), (f"checkout|{ip}|{email}", 5)):
                hashed = hashlib.sha256(key.encode()).hexdigest()
                attempt = c.execute("SELECT * FROM client_login_attempts WHERE key=?", (hashed,)).fetchone()
                failures = (attempt["failures"] if attempt and now - attempt["updated"] < 3600 else 0) + 1
                c.execute("INSERT OR REPLACE INTO client_login_attempts VALUES(?,?,?,?)",
                          (hashed, failures, now + 3600 if failures > limit else 0, now))
                if failures > limit:
                    c.commit()
                    raise HTTPException(429, "Muitos pedidos em pouco tempo. Aguarde e tente novamente.")
            pending = c.execute(
                "SELECT * FROM robot_requests WHERE customer_id IS NULL AND plan_id=? "
                "AND lower(buyer_email)=? AND status='pending' AND created>? ORDER BY id DESC LIMIT 1",
                (plan_id, email, now - 86400)).fetchone()
            if pending:
                rid, already = pending["id"], True
            else:
                rid = c.execute(
                    "INSERT INTO robot_requests(customer_id,plan_id,amount,status,created,kind,"
                    "buyer_name,buyer_email,buyer_phone,source) VALUES(NULL,?,?,'pending',?,'plan',?,?,?,"
                    "'public_checkout')", (plan_id, amount, now, name, email, phone)).lastrowid
                already = False
                audit(c, "public_checkout", "robot_public_checkout_request", rid)
                notify(c, f"Nova assinatura aguardando Pix #{rid}",
                       f"Cliente: {name} · {phone} · {email}\nPlano {plan['name']} · "
                       f"R$ {amount / 100:.2f}/mês. Confira o pagamento e libere em "
                       "Área do cliente › Clientes. Ao liberar, a conta é criada e o "
                       "acesso é enviado ao e-mail automaticamente.")
            manual_pix = None
            if setting(c, "pix_key") and setting(c, "pix_name"):
                manual_pix = {"pix_key": setting(c, "pix_key"), "pix_name": setting(c, "pix_name"),
                              "pix_bank": setting(c, "pix_bank") or "Confira no aplicativo do banco"}
            return {"ok": True, "request": rid, "already": already, "amount": amount,
                    "plan": plan["name"], "manual_pix": manual_pix,
                    "message": "Pedido recebido. Após a confirmação do pagamento, sua conta "
                               "é criada automaticamente e o acesso chega no seu e-mail."}

    @app.get("/api/cliente/robos/avatar/{profile}")
    def client_robot_avatar(profile: str, customer=Depends(require_client)):
        # Mesma foto real do catálogo do Master (AVATARS em robots-pro.js).
        import base64 as _b64
        from pathlib import Path as _Path
        from fastapi.responses import Response as _Response
        src = (_Path(__file__).parent / "static" / "shelby-play" / "robots-pro.js").read_text(encoding="utf-8")
        m = re.search(r"(?:^|[,{\s])" + re.escape(profile) + r":\s*'data:image/(\w+);base64,([^']+)'", src)
        if not m:
            raise HTTPException(404, "Foto não encontrada.")
        return _Response(content=_b64.b64decode(m.group(2)),
                         media_type=f"image/{m.group(1)}",
                         headers={"Cache-Control": "private, max-age=86400"})

    @app.get("/api/cliente/robos")
    def client_robots(customer=Depends(require_client)):
        with db() as c:
            upgrade(c)
            sub = subscription(c, customer["id"])
            robots = [client_public(c, own_robot(c, customer["id"], aid))
                      for aid in owned_ids(c, customer["id"])]
            catalog = [{"profile": i["profile"], "name": i["name"], "channel": i["channel"],
                        "prefix": i["prefix"], "description": i["description"],
                        "image": f"/api/cliente/robos/avatar/{i['profile']}"}
                       for i in R.CATALOG]
            return {"subscription": sub, "plans": plans(c, only_active=True),
                    "credit_packs": credit_packs(c, only_active=True),
                    "credit_costs": credit_costs(c),
                    "credits": credit_balance(c, customer["id"]),
                    "banners": banners(c, only_active=True),
                    "notices": notices_for(c, customer["id"]),
                    "profile": client_profile(c, customer["id"], customer["name"]),
                    "robots": robots, "catalog": catalog,
                    "groups_used": groups_used(c, customer["id"]),
                    "payment": "manual",
                    "payment_note": "Renovação conferida pela equipe. O Pix automático ainda não está ligado."}

    @app.post("/api/cliente/robos")
    def client_create(body: R.NewRobot, customer=Depends(require_client)):
        with db() as c:
            upgrade(c)
            sub = require_active(c, customer["id"])
            if len(owned_ids(c, customer["id"])) >= int(sub["max_robots_eff"] or 1):
                raise HTTPException(409, "Seu plano já está no limite de robôs. Use Shelby Coins para um extra ou suba de plano.")
            item = R.PROFILES[body.profile]
            if body.profile == "zapgram" and not sub["forwarding_eff"]:
                raise HTTPException(403, "Encaminhamento entre canais é do plano Completo.")
            token = (body.token or "").strip()
            if item["channel"] == "telegram" and not re.fullmatch(r"\d{5,20}:[A-Za-z0-9_-]{20,150}", token):
                raise HTTPException(422, "Token do BotFather inválido. Crie um bot só para os grupos e cole o token dele.")
            if c.execute("SELECT count(*) FROM service_accounts").fetchone()[0] >= 20:
                raise HTTPException(409, "Limite de contas neste servidor. Fale com a equipe em Suporte.")
            if item["channel"] == "telegram":
                existing = [r[0] for r in c.execute(
                    "SELECT token FROM service_accounts WHERE channel='telegram' AND token!=''")]
                primary = c.execute("SELECT value FROM settings WHERE key='telegram_token'").fetchone()
                if primary and primary[0]:
                    existing.append(primary[0])
                if any(decrypt(saved) == token for saved in existing):
                    raise HTTPException(409, "Este bot já está em uso. Crie um bot exclusivo para os grupos.")
            name = body.name.strip() or item["name"]
            account_id = c.execute(
                "INSERT INTO service_accounts(name,channel,purpose,attendance,marketing,token) "
                "VALUES(?,?,'robots',0,0,?)",
                (name, item["channel"], encrypt(token) if token else "")).lastrowid
            c.execute("INSERT INTO robot_configs(account_id,profile,prefix,updated) VALUES(?,?,?,?)",
                      (account_id, body.profile, item.get("prefix", "!"), time.time()))
            c.execute("INSERT INTO robot_ownership(account_id,customer_id,created) VALUES(?,?,?)",
                      (account_id, customer["id"], time.time()))
            R.log_robot(c, account_id, "Robô criado pelo cliente. Aguardando conectar.", "ok")
            audit(c, "cliente", "robot_created", f"{customer['id']}:{account_id}")
            return client_public(c, own_robot(c, customer["id"], account_id))

    @app.post("/api/cliente/robos/{account_id}/switch")
    def client_switch(account_id: int, body: R.SwitchRobot, customer=Depends(require_client)):
        with db() as c:
            upgrade(c)
            require_active(c, customer["id"])
            row = own_robot(c, customer["id"], account_id)
            if row["channel"] != "whatsapp":
                raise HTTPException(409, "Trocar sem desconectar é só entre robôs de WhatsApp, no mesmo número.")
            item = R.PROFILES[body.profile]
            if R.config_of(c, account_id)["profile"] != body.profile:
                name = body.name.strip() or item["name"]
                c.execute("UPDATE service_accounts SET name=? WHERE id=?", (name, account_id))
                c.execute(
                    "INSERT INTO robot_configs(account_id,profile,prefix,description,commands,source_name,updated) "
                    "VALUES(?,?,?,?,?,?,?) ON CONFLICT(account_id) DO UPDATE SET profile=excluded.profile,"
                    "prefix=excluded.prefix,description=excluded.description,commands=excluded.commands,"
                    "source_name='',updated=excluded.updated",
                    (account_id, body.profile, item.get("prefix", "!"), item["description"],
                     json.dumps(item["commands"]), "", time.time()))
                R.log_robot(c, account_id, f"Cliente trocou o robô para {item['name']} no mesmo número.", "ok")
            audit(c, "cliente", "robot_switch", f"{customer['id']}:{account_id}:{body.profile}")
            return client_public(c, own_robot(c, customer["id"], account_id))

    @app.post("/api/cliente/robos/{account_id}/action")
    def client_action(account_id: int, body: R.RobotAction, customer=Depends(require_client)):
        if body.action not in ("connect", "pair", "refresh", "disconnect", "groups",
                               "restart", "pause", "resume", "stop"):
            raise HTTPException(403, "Ação não disponível na Área do Cliente.")
        with db() as c:
            upgrade(c)
            row = own_robot(c, customer["id"], account_id)
            if body.action in ("connect", "pair", "resume", "restart"):
                sub = require_active(c, customer["id"])
                running = sum(1 for aid in owned_ids(c, customer["id"])
                              if aid != account_id and R.config_of(c, aid)["state"] == "running")
                if running >= int(sub["max_robots_eff"] or 1):
                    raise HTTPException(409, "Seu plano já está no limite de robôs ligados. Pause outro ou suba de plano.")
            phone = ""
            if body.action == "pair":
                if row["channel"] != "whatsapp":
                    raise HTTPException(409, "Código de pareamento é só para WhatsApp")
                phone = re.sub(r"\D", "", body.phone)
                if not re.fullmatch(r"[1-9]\d{9,14}", phone):
                    raise HTTPException(422, "Digite o número do robô com DDI e DDD. Ex.: 5562999998888")
            if body.action in ("disconnect", "stop"):
                c.execute("UPDATE service_accounts SET enabled=0,qr='',pair_code='' WHERE id=?", (account_id,))
            elif body.action not in ("pause", "groups", "refresh"):
                c.execute("UPDATE service_accounts SET enabled=1 WHERE id=?", (account_id,))
            new_state = {"pause": "paused", "stop": "stopped", "disconnect": "stopped",
                         "resume": "running", "restart": "running",
                         "connect": "running", "pair": "running"}.get(body.action)
            if new_state:
                c.execute(
                    "INSERT INTO robot_configs(account_id,state,updated) VALUES(?,?,?) "
                    "ON CONFLICT(account_id) DO UPDATE SET state=excluded.state,updated=excluded.updated",
                    (account_id, new_state, time.time()))
            if body.action in ("connect", "pair"):
                hung = c.execute(
                    "SELECT 1 FROM account_commands WHERE account_id=? AND action IN ('connect','pair') "
                    "AND status IN ('pending','processing') AND created<?",
                    (account_id, time.time() - 45)).fetchone()
                c.execute(
                    "UPDATE account_commands SET status='failed',message='Substituído por novo clique' "
                    "WHERE account_id=? AND action IN ('connect','pair') AND status='pending'", (account_id,))
                if hung or time.time() - (row.get("updated") or 0) > 90:
                    c.execute("UPDATE service_accounts SET worker_epoch=worker_epoch+1 WHERE id=?", (account_id,))
                if not (row["status"] == "connected" and time.time() - (row.get("updated") or 0) < 35):
                    c.execute("UPDATE service_accounts SET status='starting',qr='',pair_code='',detail=? WHERE id=?",
                              ("Gerando o código de pareamento…" if body.action == "pair"
                               else "Gerando o QR Code…", account_id))
            if body.action in ("connect", "pair") or not c.execute(
                    "SELECT 1 FROM account_commands WHERE account_id=? AND action=? "
                    "AND status IN ('pending','processing') AND created>?",
                    (account_id, body.action, time.time() - 120)).fetchone():
                c.execute("INSERT INTO account_commands(account_id,action,created,phone) VALUES(?,?,?,?)",
                          (account_id, body.action, time.time(), phone))
            R.log_robot(c, account_id, "Cliente: ação " + body.action, "info")
            audit(c, "cliente", "robot_" + body.action, f"{customer['id']}:{account_id}")
            return {"ok": True}

    @app.put("/api/cliente/robos/{account_id}/config")
    def client_config(account_id: int, body: R.RobotConfig, customer=Depends(require_client)):
        with db() as c:
            upgrade(c)
            sub = require_active(c, customer["id"])
            row = own_robot(c, customer["id"], account_id)
            current = R.config_of(c, account_id)
            for key in R.TOGGLES:
                value = getattr(body, key)
                if value is not None:
                    current[key] = value
            if body.prefix is not None:
                prefix = body.prefix.strip()
                if not re.fullmatch(r"[^\s\w]{1,3}", prefix):
                    raise HTTPException(422, "Prefixo inválido. Use de 1 a 3 sinais, ex.: ! ou / ou .")
                current["prefix"] = prefix
            for field, label in (("owner_number", "número do dono"), ("bot_number", "número do robô")):
                value = getattr(body, field)
                if value is not None:
                    digits = re.sub(r"\D", "", value)
                    if digits and not re.fullmatch(r"[1-9]\d{9,14}", digits):
                        raise HTTPException(422, f"Digite o {label} com DDI e DDD. Ex.: 5562999998888")
                    current[field] = digits
            if body.authorized_admins is not None:
                current["authorized_admins"] = R.clean_authorized_admins(body.authorized_admins)
            if body.owner_name is not None:
                current["owner_name"] = body.owner_name.strip()
            if body.zapgram is not None:
                if current["profile"] != "zapgram" or not sub["forwarding_eff"]:
                    raise HTTPException(403, "Encaminhamento entre canais é do plano Completo.")
                cleaned = R.clean_zapgram(c, body.zapgram)
                wa = cleaned.get("whatsapp_account_id")
                if wa and wa not in owned_ids(c, customer["id"]):
                    raise HTTPException(403, "Escolha um robô de WhatsApp da sua conta para enviar aos grupos.")
                settings = dict(current.get("settings") or {})
                settings["zapgram"] = cleaned
                current["settings"] = settings
            if body.name is not None:
                name = body.name.strip()
                if not name:
                    raise HTTPException(422, "Digite o nome do robô")
                c.execute("UPDATE service_accounts SET name=? WHERE id=?", (name, account_id))
            c.execute(
                "INSERT INTO robot_configs(account_id,profile,antilink,welcome,antispam,interactions,"
                "prefix,owner_name,owner_number,bot_number,authorized_admins,state,description,source_name,settings,updated) "
                "VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) ON CONFLICT(account_id) DO UPDATE SET "
                "antilink=excluded.antilink,welcome=excluded.welcome,antispam=excluded.antispam,"
                "interactions=excluded.interactions,prefix=excluded.prefix,owner_name=excluded.owner_name,"
                "owner_number=excluded.owner_number,bot_number=excluded.bot_number,"
                "authorized_admins=excluded.authorized_admins,settings=excluded.settings,updated=excluded.updated",
                (account_id, current["profile"], int(current["antilink"]), int(current["welcome"]),
                 int(current["antispam"]), int(current["interactions"]), current["prefix"],
                 current["owner_name"], current["owner_number"], current["bot_number"],
                 json.dumps(current.get("authorized_admins") or []), current["state"],
                 current["description"], current["source_name"],
                 json.dumps(current.get("settings") or {}), time.time()))
            R.log_robot(c, account_id, "Configuração salva pelo cliente. Já vale no grupo.", "ok")
            audit(c, "cliente", "robot_config", f"{customer['id']}:{account_id}")
            return {"ok": True, "config": {k: v for k, v in R.config_of(c, account_id).items()
                                           if k != "commands"}}

    @app.get("/api/cliente/robos/{account_id}/groups")
    def client_groups(account_id: int, customer=Depends(require_client)):
        with db() as c:
            upgrade(c)
            own_robot(c, customer["id"], account_id)
            protected = {R.normalize_group_peer(p) for p in R.protected_peers(c, account_id)}
            rows = c.execute(
                "SELECT peer,name,available,kind FROM marketing_groups WHERE account_id=? ORDER BY name",
                (account_id,)).fetchall()
            return [{"peer": r["peer"], "name": r["name"], "available": bool(r["available"]),
                     "kind": r["kind"],
                     "protected": R.normalize_group_peer(r["peer"]) in protected} for r in rows]

    @app.put("/api/cliente/robos/{account_id}/groups")
    def client_save_groups(account_id: int, body: R.RobotGroups, customer=Depends(require_client)):
        with db() as c:
            upgrade(c)
            sub = require_active(c, customer["id"])
            own_robot(c, customer["id"], account_id)
            known = {R.normalize_group_peer(r[0]): r[0] for r in c.execute(
                "SELECT peer FROM marketing_groups WHERE account_id=?", (account_id,))}
            chosen = [known[R.normalize_group_peer(p)] for p in dict.fromkeys(body.peers)
                      if R.normalize_group_peer(p) in known]
            others = groups_used(c, customer["id"]) - len(R.protected_peers(c, account_id))
            if others + len(chosen) > int(sub["max_groups_eff"] or 0):
                raise HTTPException(
                    409, f"Seu plano permite até {sub['max_groups_eff']} grupos no total. "
                         "Desmarque algum, use Shelby Coins para extra ou suba de plano.")
            c.execute("UPDATE robot_groups SET protected=0,updated=? WHERE account_id=?",
                      (time.time(), account_id))
            for peer in chosen:
                c.execute(
                    "INSERT INTO robot_groups(account_id,peer,protected,updated) VALUES(?,?,1,?) "
                    "ON CONFLICT(account_id,peer) DO UPDATE SET protected=1,updated=excluded.updated",
                    (account_id, peer, time.time()))
            R.log_robot(c, account_id, f"Cliente marcou {len(chosen)} grupo(s).", "ok")
            audit(c, "cliente", "robot_groups", f"{customer['id']}:{account_id}:{len(chosen)}")
            return {"ok": True, "protected": len(chosen),
                    "groups_used": groups_used(c, customer["id"]), "max_groups": sub["max_groups_eff"]}

    @app.put("/api/cliente/robos/perfil")
    def client_profile_edit(body: dict, customer=Depends(require_client)):
        theme = str(body.get("theme") or "dark")
        if theme not in ("dark", "light"):
            raise HTTPException(422, "Tema inválido. Escolha claro ou escuro.")
        name = str(body.get("display_name") or "").strip()[:80]
        with db() as c:
            upgrade(c)
            c.execute("INSERT INTO robot_client_profile(customer_id,display_name,theme,updated) "
                      "VALUES(?,?,?,?) ON CONFLICT(customer_id) DO UPDATE SET "
                      "display_name=excluded.display_name,theme=excluded.theme,updated=excluded.updated",
                      (customer["id"], name, theme, time.time()))
            audit(c, "cliente", "robot_profile", f"{customer['id']}:{theme}")
            return {"ok": True, "profile": client_profile(c, customer["id"], customer["name"])}

    @app.post("/api/cliente/robos/avisos/{notice_id}/ler")
    def client_notice_read(notice_id: int, customer=Depends(require_client)):
        with db() as c:
            upgrade(c)
            row = c.execute("SELECT id FROM robot_notices WHERE id=? AND active=1 "
                            "AND (customer_id IS NULL OR customer_id=?)",
                            (notice_id, customer["id"])).fetchone()
            if not row:
                raise HTTPException(404, "Aviso não encontrado")
            c.execute("INSERT OR REPLACE INTO robot_notice_reads(customer_id,notice_id,read_at) "
                      "VALUES(?,?,?)", (customer["id"], notice_id, time.time()))
            return {"ok": True}

    @app.post("/api/cliente/robos/creditos")
    def client_buy_credits(body: dict, customer=Depends(require_client)):
        """Pedido de compra de Shelby Coins: liberação manual do Master."""
        from .notifications import notify
        try:
            pack_id = int(body.get("pack_id"))
        except (TypeError, ValueError):
            raise HTTPException(400, "Escolha um pacote de Shelby Coins.")
        with db() as c:
            upgrade(c)
            pack = c.execute("SELECT * FROM robot_credit_packs WHERE id=? AND active=1",
                             (pack_id,)).fetchone()
            if not pack:
                raise HTTPException(404, "Pacote não encontrado")
            if int(pack["coins"] or 0) < MIN_CREDIT_PURCHASE:
                raise HTTPException(400, "A compra mínima é de 250 Shelby Coins.")
            pending = c.execute(
                "SELECT id FROM robot_requests WHERE customer_id=? AND pack_id=? "
                "AND kind='credits' AND status='pending' AND created>?",
                (customer["id"], pack_id, time.time() - 86400)).fetchone()
            if pending:
                return {"ok": True, "request": pending["id"], "already": True,
                        "message": "Seu pedido já foi enviado. A equipe confere e libera as Shelby Coins aqui."}
            rid = c.execute(
                "INSERT INTO robot_requests(customer_id,plan_id,amount,status,created,kind,pack_id,coins) "
                "VALUES(?,NULL,?,'pending',?,'credits',?,?)",
                (customer["id"], pack["price"], time.time(), pack_id, pack["coins"])).lastrowid
            audit(c, "cliente", "robot_credit_request", f"{customer['id']}:{rid}")
            notify(c, f"Pedido de Shelby Coins #{rid}",
                   f"Cliente: {customer['name']} · {pack['coins']} Shelby Coins · "
                   f"R$ {pack['price'] / 100:.2f}. Confira o pagamento e libere em "
                   "Robôs de grupos › Planos e clientes.")
            return {"ok": True, "request": rid, "amount": pack["price"],
                    "coins": pack["coins"],
                    "message": "Pedido enviado! A equipe confere o pagamento e libera "
                               "as Shelby Coins aqui na sua área. O Pix automático ainda não está ligado."}

    @app.post("/api/cliente/robos/extras")
    def client_buy_extra(body: dict, customer=Depends(require_client)):
        kind = str(body.get("kind") or "")
        if kind not in ("groups", "robots", "forwarding"):
            raise HTTPException(400, "Extra inválido.")
        with db() as c:
            upgrade(c)
            require_active(c, customer["id"])
            costs = credit_costs(c)
            cost = {"groups": costs["groups_cost"], "robots": costs["robot_cost"],
                    "forwarding": costs["forwarding_cost"]}[kind]
            balance = credit_move(c, customer["id"], -int(cost), f"Extra {kind} por 30 dias")
            row = c.execute("SELECT expires_at FROM robot_extras WHERE customer_id=? AND kind=?",
                            (customer["id"], kind)).fetchone()
            expires = max(time.time(), row[0] if row else 0) + 30 * 86400
            c.execute("INSERT INTO robot_extras(customer_id,kind,expires_at,updated) VALUES(?,?,?,?) "
                      "ON CONFLICT(customer_id,kind) DO UPDATE SET expires_at=excluded.expires_at,"
                      "updated=excluded.updated", (customer["id"], kind, expires, time.time()))
            audit(c, "cliente", "robot_extra", f"{customer['id']}:{kind}")
            return {"ok": True, "credits": balance, "kind": kind, "expires_at": expires,
                    "subscription": subscription(c, customer["id"])}

    @app.post("/api/cliente/robos/renovar")
    def client_renew(body: dict, customer=Depends(require_client)):
        """Pedido de compra/renovação: liberação manual do Master (Pix automático
        ainda não ligado, sem teste de pagamento)."""
        from .notifications import notify
        try:
            plan_id = int(body.get("plan_id"))
        except (TypeError, ValueError):
            raise HTTPException(400, "Escolha um plano.")
        with db() as c:
            upgrade(c)
            plan = c.execute("SELECT * FROM robot_plans WHERE id=? AND active=1", (plan_id,)).fetchone()
            if not plan:
                raise HTTPException(404, "Plano não encontrado")
            pending = c.execute(
                "SELECT id FROM robot_requests WHERE customer_id=? AND plan_id=? AND status='pending' "
                "AND created>?", (customer["id"], plan_id, time.time() - 86400)).fetchone()
            if pending:
                return {"ok": True, "request": pending["id"], "already": True,
                        "message": "Seu pedido já foi enviado. A equipe confere e libera aqui na sua área."}
            amount = plan["price_launch"] or plan["price_base"]
            rid = c.execute(
                "INSERT INTO robot_requests(customer_id,plan_id,amount,status,created) "
                "VALUES(?,?,?,'pending',?)", (customer["id"], plan_id, amount, time.time())).lastrowid
            audit(c, "cliente", "robot_renew_request", f"{customer['id']}:{rid}")
            notify(c, f"Pedido de plano de robô #{rid}",
                   f"Cliente: {customer['name']} · Plano {plan['name']} · "
                   f"R$ {amount / 100:.2f}/mês. Confira o pagamento e libere em "
                   "Robôs de grupos › Planos e clientes.")
            return {"ok": True, "request": rid, "amount": amount, "plan": plan["name"],
                    "message": "Pedido enviado! A equipe confere o pagamento e libera o plano "
                               "aqui na sua área. O Pix automático ainda não está ligado."}
