# atlaschain.py
# Atlaschain Bot - VERSION 5 (FULL REPAIR & ADMIN PANEL)
# Currency: Atlaschain Points (AP) / BRL (R$)
# Language: Portuguese (PT-BR)

import os
import telebot
from telebot import types
import logging
import time
import sys
import threading
import requests
import json
from datetime import datetime, timedelta
from sqlalchemy import create_engine, Column, Integer, String, Float, Boolean, DateTime, ForeignKey, UniqueConstraint, text
from sqlalchemy.orm import declarative_base, sessionmaker, relationship, Session
from sqlalchemy.sql import func
from flask import Flask, request, jsonify

# --- Instalação Automática de Dependências ---
def install_dependencies():
    try:
        import telebot
        import sqlalchemy
        import flask
        import requests
    except ImportError:
        print("Instalando dependências faltantes...")
        os.system(f"{sys.executable} -m pip install pyTelegramBotAPI sqlalchemy flask requests")
        print("Dependências instaladas. Reiniciando...")
        os.execv(sys.executable, ['python3'] + sys.argv)

install_dependencies()

# --- Logging Configuration ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
    handlers=[
        logging.FileHandler("bot_debug.log"),
        logging.StreamHandler(sys.stdout)
    ]
)
logger = logging.getLogger(__name__)

# --- Settings and Constants ---
TELEGRAM_BOT_TOKEN = "8350674680:AAE4IiN-zPGSNjd-tqhWJxGkNFIGYuR-Kug"
BOT_NAME = "Atlaschain"
ADMIN_IDS = [7365028334, 7751043825]
OFFICIAL_WALLET = "0x072EfdA7deE328730ff533890FD5c1402a4d0F92" 

# KirvusPay Credentials
KIRVUS_CLIENT_ID = "jvmmonteiroo_smppibz4j7xeldmo"
KIRVUS_CLIENT_SECRET = "88d7zulfisj89hluxpma261noyx8df8rkw8zojt3l1yua9y4sqyr9hlji0ugms88"
KIRVUS_BASE_URL = "https://app.kirvuspay.com.br/api/v1"

# Economy (Preços em Reais)
POWERCOIN_PER_BRL = 1000.0
MIN_WITHDRAWAL_BRL = 40.0
TAP_COOLDOWN_HOURS = 4
TAP_BONUS_PERCENT = 0.005
REFERRAL_REWARD = 100.0

# Assets
WELCOME_IMAGE_URL = "https://carder.top/imagens/1773250041517-58819195.jpg"

# --- 1. DATABASE ---
Base = declarative_base()

class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    telegram_id = Column(Integer, unique=True, nullable=False)
    username = Column(String, nullable=True)
    full_name = Column(String, nullable=True)
    powercoin_balance = Column(Float, default=0.0)
    mining_rate_per_hour = Column(Float, default=0.5)
    last_mining_update = Column(DateTime, default=func.now())
    last_tap_time = Column(DateTime, default=datetime(1970, 1, 1))
    referred_by = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=func.now())
    is_banned = Column(Boolean, default=False)
    
    equipments = relationship("UserEquipment", back_populates="user", cascade="all, delete-orphan")
    powers = relationship("UserPower", back_populates="user", cascade="all, delete-orphan")
    missions = relationship("UserMission", back_populates="user", cascade="all, delete-orphan")
    withdrawals = relationship("WithdrawalRequest", back_populates="user", cascade="all, delete-orphan")

class Equipment(Base):
    __tablename__ = 'equipments'
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True)
    price_powercoin = Column(Float)
    multiplier = Column(Float)

class UserEquipment(Base):
    __tablename__ = 'user_equipments'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    equipment_id = Column(Integer, ForeignKey('equipments.id'))
    user = relationship("User", back_populates="equipments")
    equipment = relationship("Equipment")

class Power(Base):
    __tablename__ = 'powers'
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True)
    price_powercoin = Column(Float)
    multiplier = Column(Float)
    duration_minutes = Column(Integer)

class UserPower(Base):
    __tablename__ = 'user_powers'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    power_id = Column(Integer, ForeignKey('powers.id'))
    expires_at = Column(DateTime)
    user = relationship("User", back_populates="powers")
    power = relationship("Power")

class Mission(Base):
    __tablename__ = 'missions'
    id = Column(Integer, primary_key=True)
    title = Column(String)
    reward_powercoin = Column(Float)
    link = Column(String)
    is_active = Column(Boolean, default=True)

class UserMission(Base):
    __tablename__ = 'user_missions'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    mission_id = Column(Integer, ForeignKey('missions.id'))
    user = relationship("User", back_populates="missions")
    mission = relationship("Mission")
    __table_args__ = (UniqueConstraint('user_id', 'mission_id', name='_user_mission_uc'),)

class CryptoPack(Base):
    __tablename__ = 'crypto_packs'
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True)
    price_brl = Column(Float)

class PurchaseRequest(Base):
    __tablename__ = 'purchase_requests'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    pack_name = Column(String)
    amount_brl = Column(Float)
    payment_method = Column(String) # 'CRYPTO' or 'PIX'
    transaction_hash = Column(String, nullable=True)
    kirvus_id = Column(String, nullable=True)
    status = Column(String, default='PENDING')
    created_at = Column(DateTime, default=func.now())

class WithdrawalRequest(Base):
    __tablename__ = 'withdrawal_requests'
    id = Column(Integer, primary_key=True)
    user_id = Column(Integer, ForeignKey('users.id'))
    amount_powercoin = Column(Float)
    amount_brl = Column(Float)
    wallet_address = Column(String)
    status = Column(String, default='PENDING')
    created_at = Column(DateTime, default=func.now())
    user = relationship("User", back_populates="withdrawals")

# --- 2. DATA MANAGEMENT ---
class DatabaseManager:
    def __init__(self, db_url="sqlite:///atlaschain.db"):
        self.engine = create_engine(db_url)
        Base.metadata.create_all(self.engine)
        self.Session = sessionmaker(bind=self.engine)

    def get_session(self) -> Session:
        return self.Session()

    def init_defaults(self):
        session = self.get_session()
        try:
            if not session.query(Equipment).first():
                equips = [("Picareta de Madeira", 0.0, 1.0), ("Picareta de Ferro", 10000.0, 1.5), ("Broca de Diamante", 50000.0, 2.5), ("Minerador Laser", 200000.0, 5.0), ("Estação Quântica", 1000000.0, 15.0)]
                for n, p, m in equips: session.add(Equipment(name=n, price_powercoin=p, multiplier=m))
            if not session.query(Power).first():
                powers = [("Poção de Velocidade", 5000.0, 2.0, 60), ("Super Carga", 15000.0, 5.0, 30), ("Adrenalina", 50000.0, 10.0, 15)]
                for n, p, m, d in powers: session.add(Power(name=n, price_powercoin=p, multiplier=m, duration_minutes=d))
            if not session.query(CryptoPack).first():
                packs = [("Bronze", 30.0), ("Prata", 50.0), ("Ouro", 100.0), ("Diamante", 500.0)]
                for n, p in packs: session.add(CryptoPack(name=n, price_brl=p))
            if not session.query(Mission).first():
                session.add(Mission(title="Seguir no Instagram", reward_powercoin=100.0, link="https://instagram.com/atlaschain"))
                session.add(Mission(title="Entrar no Canal Telegram", reward_powercoin=200.0, link="https://t.me/atlaschain_news"))
            session.commit()
        finally: session.close()

db_manager = DatabaseManager()
db_manager.init_defaults()
bot = telebot.TeleBot(TELEGRAM_BOT_TOKEN, parse_mode="Markdown")

# --- 3. GAME LOGIC ---
class GameLogic:
    @staticmethod
    def get_active_multiplier(user: User) -> float:
        now = datetime.now()
        equip_mult = max([ue.equipment.multiplier for ue in user.equipments] + [1.0]) if user.equipments else 1.0
        power_mult = 1.0
        for up in [up for up in user.powers if up.expires_at > now]: power_mult *= up.power.multiplier
        return equip_mult * power_mult

    @staticmethod
    def update_balance(session: Session, user: User):
        now = datetime.now()
        diff_hours = (now - user.last_mining_update).total_seconds() / 3600.0
        mult = GameLogic.get_active_multiplier(user)
        earned = user.mining_rate_per_hour * mult * diff_hours
        user.powercoin_balance += max(0.0, earned)
        user.last_mining_update = now
        session.commit()

# --- 4. KIRVUSPAY INTEGRATION ---
class KirvusPay:
    @staticmethod
    def create_pix_payment(amount_brl, identifier, user_name, user_email):
        headers = {
            "x-public-key": KIRVUS_CLIENT_ID,
            "x-secret-key": KIRVUS_CLIENT_SECRET,
            "Content-Type": "application/json"
        }
        payload = {
            "identifier": identifier,
            "amount": amount_brl,
            "client": {
                "name": user_name or "Cliente Atlaschain",
                "email": user_email or f"user_{identifier}@atlaschain.bot",
                "phone": "(11) 99999-9999",
                "document": "000.000.000-00"
            },
            "metadata": {"bot": "Atlaschain", "type": "deposit"}
        }
        try:
            response = requests.post(f"{KIRVUS_BASE_URL}/gateway/pix/receive", json=payload, headers=headers)
            if response.status_code in [200, 201]:
                return response.json()
            else:
                logger.error(f"KirvusPay Error: {response.status_code} - {response.text}")
                return None
        except Exception as e:
            logger.error(f"KirvusPay Exception: {e}")
            return None

# --- 5. WEBHOOK SERVER (FLASK) ---
app = Flask(__name__)

@app.route('/webhook/kirvus', methods=['POST'])
def kirvus_webhook():
    data = request.json
    if not data: return jsonify({"error": "No data"}), 400
    event = data.get("event")
    transaction = data.get("transaction", {})
    identifier = transaction.get("identifier")
    status = transaction.get("status")
    if event == "TRANSACTION_PAID" or status == "COMPLETED":
        session = db_manager.get_session()
        try:
            req = session.query(PurchaseRequest).filter_by(kirvus_id=transaction.get("id")).first()
            if not req: req = session.query(PurchaseRequest).filter_by(id=identifier).first()
            if req and req.status != 'APPROVED':
                approve_purchase(session, req)
        finally: session.close()
    return jsonify({"status": "ok"}), 200

def approve_purchase(session, req):
    req.status = 'APPROVED'
    u = session.query(User).get(req.user_id)
    coins = req.amount_brl * POWERCOIN_PER_BRL
    u.powercoin_balance += coins
    if u.referred_by:
        referrer = session.query(User).filter_by(telegram_id=u.referred_by).first()
        if referrer:
            referrer.powercoin_balance += REFERRAL_REWARD
            try: bot.send_message(u.referred_by, f"🎁 Você recebeu {REFERRAL_REWARD:,.0f} AP porque seu indicado @{u.username or u.telegram_id} investiu!")
            except: pass
    session.commit()
    try: bot.send_message(u.telegram_id, f"✅ Seu depósito de R$ {req.amount_brl:.2f} foi aprovado! +{coins:,.0f} AP adicionados.")
    except: pass

def run_flask():
    try: app.run(host='0.0.0.0', port=5001)
    except Exception as e: logger.error(f"Erro ao iniciar Flask: {e}")

# --- 6. INTERFACE AND COMMANDS ---
def get_main_keyboard():
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("⛏️ COMEÇAR MINERAÇÃO", callback_data="view_mining"))
    kb.row(types.InlineKeyboardButton("⚡ BOOSTS", callback_data="view_powers"), types.InlineKeyboardButton("📈 INVESTIR", callback_data="view_invest"))
    kb.row(types.InlineKeyboardButton("📜 MISSÕES", callback_data="view_missions"), types.InlineKeyboardButton("🏆 RANKING", callback_data="view_ranking"))
    kb.row(types.InlineKeyboardButton("👥 INDICAR", callback_data="view_referral"), types.InlineKeyboardButton("👤 PERFIL", callback_data="view_profile"))
    kb.add(types.InlineKeyboardButton("💰 SACAR", callback_data="view_withdraw"))
    return kb

@bot.message_handler(commands=['start'])
def start(message):
    user_id = message.from_user.id
    session = db_manager.get_session()
    try:
        user = session.query(User).filter_by(telegram_id=user_id).first()
        if not user:
            ref_id = None
            args = message.text.split()
            if len(args) > 1:
                try: ref_id = int(args[1])
                except: ref_id = None
            user = User(telegram_id=user_id, username=message.from_user.username, full_name=message.from_user.full_name, referred_by=ref_id)
            session.add(user); session.commit()
            basic = session.query(Equipment).filter_by(name="Picareta de Madeira").first()
            if basic: session.add(UserEquipment(user_id=user.id, equipment_id=basic.id))
            session.commit()
        
        if user.is_banned:
            bot.send_message(message.chat.id, "❌ Você está banido deste bot.")
            return

        text = f"👋 **Bem-vindo ao {BOT_NAME}!**\n\nPronto para minerar **Atlaschain Points (AP)**?\n🚀 **Comece agora!**"
        if WELCOME_IMAGE_URL: bot.send_photo(message.chat.id, WELCOME_IMAGE_URL, caption=text, reply_markup=get_main_keyboard())
        else: bot.send_message(message.chat.id, text, reply_markup=get_main_keyboard())
    finally: session.close()

@bot.callback_query_handler(func=lambda call: True)
def callback_handler(call):
    user_id = call.from_user.id
    session = db_manager.get_session()
    try:
        user = session.query(User).filter_by(telegram_id=user_id).first()
        if not user: return
        if user.is_banned:
            bot.answer_callback_query(call.id, "❌ Você está banido.")
            return

        def safe_edit(text, reply_markup=None):
            try:
                if call.message.photo:
                    bot.send_message(call.message.chat.id, text, reply_markup=reply_markup)
                    try: bot.delete_message(call.message.chat.id, call.message.message_id)
                    except: pass
                else: bot.edit_message_text(text, call.message.chat.id, call.message.message_id, reply_markup=reply_markup)
            except: bot.send_message(call.message.chat.id, text, reply_markup=reply_markup)

        if call.data == "main_menu":
            if WELCOME_IMAGE_URL:
                bot.send_photo(call.message.chat.id, WELCOME_IMAGE_URL, caption=f"👋 **Bem-vindo ao {BOT_NAME}!**", reply_markup=get_main_keyboard())
                try: bot.delete_message(call.message.chat.id, call.message.message_id)
                except: pass
            else: safe_edit(f"👋 **Bem-vindo ao {BOT_NAME}!**", reply_markup=get_main_keyboard())

        elif call.data == "view_mining":
            GameLogic.update_balance(session, user)
            mult = GameLogic.get_active_multiplier(user)
            text = f"⛏️ **Área de Mineração**\n\n💰 Saldo: {user.powercoin_balance:,.2f} AP\n⚡ Taxa: {user.mining_rate_per_hour * mult:,.2f} AP/h"
            safe_edit(text, reply_markup=types.InlineKeyboardMarkup([[types.InlineKeyboardButton("⬅️ Voltar", callback_data="main_menu")]]))

        elif call.data == "view_powers":
            powers = session.query(Power).all()
            kb = types.InlineKeyboardMarkup()
            for p in powers:
                kb.add(types.InlineKeyboardButton(f"⚡ {p.name} - {p.price_powercoin:,.0f} AP", callback_data=f"buy_power_{p.id}"))
            kb.add(types.InlineKeyboardButton("⬅️ Voltar", callback_data="main_menu"))
            safe_edit("⚡ **Boosts Disponíveis:**\nAumente sua velocidade de mineração temporariamente!", reply_markup=kb)

        elif call.data.startswith("buy_power_"):
            pid = int(call.data.split("_")[-1])
            power = session.get(Power, pid)
            GameLogic.update_balance(session, user)
            if user.powercoin_balance >= power.price_powercoin:
                user.powercoin_balance -= power.price_powercoin
                expires = datetime.now() + timedelta(minutes=power.duration_minutes)
                session.add(UserPower(user_id=user.id, power_id=power.id, expires_at=expires))
                session.commit()
                bot.answer_callback_query(call.id, f"✅ {power.name} ativado!")
                callback_handler(call) # Refresh
            else:
                bot.answer_callback_query(call.id, "❌ Saldo insuficiente!", show_alert=True)

        elif call.data == "view_profile":
            GameLogic.update_balance(session, user)
            mult = GameLogic.get_active_multiplier(user)
            text = (f"👤 **Seu Perfil**\n\n"
                    f"🆔 ID: `{user.telegram_id}`\n"
                    f"💰 Saldo: {user.powercoin_balance:,.2f} AP\n"
                    f"⚡ Multiplicador: {mult:.1f}x\n"
                    f"📅 Membro desde: {user.created_at.strftime('%d/%m/%Y')}")
            safe_edit(text, reply_markup=types.InlineKeyboardMarkup([[types.InlineKeyboardButton("⬅️ Voltar", callback_data="main_menu")]]))

        elif call.data == "view_withdraw":
            GameLogic.update_balance(session, user)
            text = (f"💰 **Saque de Saldo**\n\n"
                    f"Seu Saldo: {user.powercoin_balance:,.2f} AP\n"
                    f"Equivalente: R$ {user.powercoin_balance / POWERCOIN_PER_BRL:.2f}\n\n"
                    f"Mínimo para saque: R$ {MIN_WITHDRAWAL_BRL:.2f} ({MIN_WITHDRAWAL_BRL * POWERCOIN_PER_BRL:,.0f} AP)\n\n"
                    f"Deseja solicitar um saque?")
            kb = types.InlineKeyboardMarkup()
            if user.powercoin_balance >= (MIN_WITHDRAWAL_BRL * POWERCOIN_PER_BRL):
                kb.add(types.InlineKeyboardButton("💸 Solicitar Saque", callback_data="request_withdraw"))
            kb.add(types.InlineKeyboardButton("⬅️ Voltar", callback_data="main_menu"))
            safe_edit(text, reply_markup=kb)

        elif call.data == "request_withdraw":
            msg = bot.send_message(call.message.chat.id, "🏦 Digite sua chave PIX ou endereço de carteira para o saque:")
            bot.register_next_step_handler(msg, process_withdrawal_step, user.id)

        elif call.data == "view_invest":
            packs = session.query(CryptoPack).all()
            kb = types.InlineKeyboardMarkup()
            for p in packs: kb.add(types.InlineKeyboardButton(f"📦 Pacote {p.name} - R$ {p.price_brl:.2f}", callback_data=f"buy_pack_{p.id}"))
            kb.add(types.InlineKeyboardButton("⬅️ Voltar", callback_data="main_menu"))
            safe_edit("📈 **Escolha um pacote de investimento:**", reply_markup=kb)

        elif call.data.startswith("buy_pack_"):
            pid = int(call.data.split("_")[-1])
            pack = session.get(CryptoPack, pid)
            kb = types.InlineKeyboardMarkup()
            kb.add(types.InlineKeyboardButton("💠 Cripto (Manual)", callback_data=f"pay_crypto_{pid}"))
            kb.add(types.InlineKeyboardButton("📱 PIX (Automático)", callback_data=f"pay_pix_{pid}"))
            kb.add(types.InlineKeyboardButton("⬅️ Voltar", callback_data="view_invest"))
            safe_edit(f"💳 **Como deseja pagar o Pacote {pack.name} (R$ {pack.price_brl:.2f})?**", reply_markup=kb)

        elif call.data.startswith("pay_crypto_"):
            pid = int(call.data.split("_")[-1])
            pack = session.get(CryptoPack, pid)
            req = PurchaseRequest(user_id=user.id, pack_name=pack.name, amount_brl=pack.price_brl, payment_method='CRYPTO', status='PENDING')
            session.add(req); session.commit()
            text = f"💠 **Depósito Cripto (Manual)**\n\nPacote: {pack.name}\nValor: R$ {pack.price_brl:.2f}\n\nEnvie o valor equivalente para a carteira abaixo:\n\n`{OFFICIAL_WALLET}`\n\nApós o envio, envie a **HASH** da transação aqui no chat."
            safe_edit(text, reply_markup=types.InlineKeyboardMarkup([[types.InlineKeyboardButton("⬅️ Voltar", callback_data="view_invest")]]))
            bot.register_next_step_handler(call.message, process_hash_submission, req.id)

        elif call.data.startswith("pay_pix_"):
            pid = int(call.data.split("_")[-1])
            pack = session.get(CryptoPack, pid)
            req = PurchaseRequest(user_id=user.id, pack_name=pack.name, amount_brl=pack.price_brl, payment_method='PIX', status='PENDING')
            session.add(req); session.commit()
            pix_data = KirvusPay.create_pix_payment(pack.price_brl, str(req.id), user.full_name, None)
            if pix_data and 'pix' in pix_data:
                req.kirvus_id = pix_data.get('transactionId')
                session.commit()
                qr_code = pix_data['pix']['code']
                msg_text = f"📱 **Pagamento via PIX**\n\nPacote: {pack.name}\nValor: R$ {pack.price_brl:.2f}\n\nCopie o código abaixo:\n\n`{qr_code}`\n\n✅ Saldo automático após o pagamento."
                safe_edit(msg_text)
            else: bot.answer_callback_query(call.id, "❌ Erro ao gerar PIX.")

        elif call.data == "view_missions":
            missions = session.query(Mission).filter_by(is_active=True).all()
            kb = types.InlineKeyboardMarkup()
            for m in missions:
                done = session.query(UserMission).filter_by(user_id=user.id, mission_id=m.id).first()
                status = "✅" if done else "🎁"
                kb.add(types.InlineKeyboardButton(f"{status} {m.title} (+{m.reward_powercoin:,.0f} AP)", callback_data=f"do_mission_{m.id}"))
            kb.add(types.InlineKeyboardButton("⬅️ Voltar", callback_data="main_menu"))
            safe_edit("📜 **Missões Disponíveis:**\nComplete para ganhar AP grátis!", reply_markup=kb)

        elif call.data.startswith("do_mission_"):
            mid = int(call.data.split("_")[-1])
            mission = session.get(Mission, mid)
            done = session.query(UserMission).filter_by(user_id=user.id, mission_id=mission.id).first()
            if done:
                bot.answer_callback_query(call.id, "Você já completou esta missão!")
            else:
                kb = types.InlineKeyboardMarkup()
                kb.add(types.InlineKeyboardButton("🔗 Abrir Link", url=mission.link))
                kb.add(types.InlineKeyboardButton("✅ Confirmar", callback_data=f"confirm_mission_{mid}"))
                safe_edit(f"🚀 **Missão:** {mission.title}\n💰 **Recompensa:** {mission.reward_powercoin:,.0f} AP\n\nClique no link abaixo e depois confirme.", reply_markup=kb)

        elif call.data.startswith("confirm_mission_"):
            mid = int(call.data.split("_")[-1])
            mission = session.get(Mission, mid)
            try:
                session.add(UserMission(user_id=user.id, mission_id=mission.id))
                user.powercoin_balance += mission.reward_powercoin
                session.commit()
                bot.answer_callback_query(call.id, "✅ Missão concluída! Recompensa creditada.")
                call.data = "view_missions"
                callback_handler(call)
            except:
                bot.answer_callback_query(call.id, "Erro ou já concluída.")

        elif call.data == "view_ranking":
            top = session.query(User).order_by(User.powercoin_balance.desc()).limit(10).all()
            text = "🏆 **Top 10 Mineradores**\n\n"
            for i, u in enumerate(top, 1):
                name = u.username or u.full_name or f"User {u.telegram_id}"
                text += f"{i}. {name} - {u.powercoin_balance:,.0f} AP\n"
            safe_edit(text, reply_markup=types.InlineKeyboardMarkup([[types.InlineKeyboardButton("⬅️ Voltar", callback_data="main_menu")]]))

        elif call.data == "view_referral":
            link = f"https://t.me/{bot.get_me().username}?start={user.telegram_id}"
            text = (f"👥 **Sistema de Indicação**\n\n"
                    f"Convide amigos e ganhe **{REFERRAL_REWARD:,.0f} AP** por cada amigo que investir!\n\n"
                    f"Seu link:\n`{link}`")
            safe_edit(text, reply_markup=types.InlineKeyboardMarkup([[types.InlineKeyboardButton("⬅️ Voltar", callback_data="main_menu")]]))

        # --- ADMIN CALLBACKS ---
        elif call.data.startswith("admin_approve_"):
            rid = int(call.data.split("_")[-1])
            req = session.get(PurchaseRequest, rid)
            if req and req.status == 'PENDING_APPROVAL':
                approve_purchase(session, req)
                bot.edit_message_text(f"{call.message.text}\n\n✅ **APROVADO POR ADMIN**", call.message.chat.id, call.message.message_id)
            else: bot.answer_callback_query(call.id, "Requisição já processada.")

        elif call.data.startswith("admin_reject_"):
            rid = int(call.data.split("_")[-1])
            req = session.get(PurchaseRequest, rid)
            if req and req.status == 'PENDING_APPROVAL':
                req.status = 'REJECTED'
                session.commit()
                bot.edit_message_text(f"{call.message.text}\n\n❌ **REJEITADO POR ADMIN**", call.message.chat.id, call.message.message_id)
                try: bot.send_message(req.user_id, "❌ Seu depósito via Cripto foi rejeitado pelo administrador.")
                except: pass
            else: bot.answer_callback_query(call.id, "Requisição já processada.")

    except Exception as e: logger.error(f"Callback Error: {e}")
    finally: session.close()

def process_withdrawal_step(message, uid):
    session = db_manager.get_session()
    try:
        user = session.get(User, uid)
        wallet = message.text
        amount_ap = user.powercoin_balance
        amount_brl = amount_ap / POWERCOIN_PER_BRL
        
        req = WithdrawalRequest(user_id=user.id, amount_powercoin=amount_ap, amount_brl=amount_brl, wallet_address=wallet)
        user.powercoin_balance = 0 # Zera o saldo ao solicitar
        session.add(req); session.commit()
        
        bot.reply_to(message, f"✅ **Solicitação enviada!**\nValor: R$ {amount_brl:.2f}\nDestino: `{wallet}`\nAguarde o processamento.")
        
        for aid in ADMIN_IDS:
            kb = types.InlineKeyboardMarkup([[
                types.InlineKeyboardButton("✅ Marcar Pago", callback_data=f"wd_pay_{req.id}"),
                types.InlineKeyboardButton("❌ Recusar", callback_data=f"wd_refuse_{req.id}")
            ]])
            bot.send_message(aid, f"💰 **Nova Solicitação de Saque**\nUsuário: @{user.username}\nValor: R$ {amount_brl:.2f}\nDestino: `{wallet}`", reply_markup=kb)
    finally: session.close()

def process_hash_submission(message, rid):
    session = db_manager.get_session()
    try:
        req = session.get(PurchaseRequest, rid)
        if req:
            req.transaction_hash = message.text
            req.status = 'PENDING_APPROVAL'
            session.commit()
            bot.reply_to(message, "✅ **HASH enviada!** Aguardando conferência do administrador.")
            for aid in ADMIN_IDS:
                kb = types.InlineKeyboardMarkup([[
                    types.InlineKeyboardButton("✅ Aprovar", callback_data=f"admin_approve_{req.id}"),
                    types.InlineKeyboardButton("❌ Rejeitar", callback_data=f"admin_reject_{req.id}")
                ]])
                text = f"💎 **Novo Depósito Cripto**\n\nUsuário: @{message.from_user.username}\nPacote: {req.pack_name}\nValor: R$ {req.amount_brl:.2f}\n\n🔗 **HASH:** `{message.text}`"
                try: bot.send_message(aid, text, reply_markup=kb)
                except: pass
    finally: session.close()

# --- 7. ADMIN PANEL (/admin) ---
@bot.message_handler(commands=['admin'])
def admin_panel(message):
    if message.from_user.id not in ADMIN_IDS:
        return
    
    kb = types.InlineKeyboardMarkup(row_width=2)
    kb.add(types.InlineKeyboardButton("➕ Adicionar Missão", callback_data="adm_add_mission"))
    kb.add(types.InlineKeyboardButton("🚫 Banir Usuário", callback_data="adm_ban_user"))
    kb.add(types.InlineKeyboardButton("📦 Ver Pacotes", callback_data="adm_view_packs"))
    kb.add(types.InlineKeyboardButton("👥 Gerenciar Usuários", callback_data="adm_manage_users"))
    bot.send_message(message.chat.id, "🛠️ **Painel Administrativo**", reply_markup=kb)

@bot.callback_query_handler(func=lambda call: call.data.startswith("adm_"))
def admin_callback_handler(call):
    if call.from_user.id not in ADMIN_IDS: return
    session = db_manager.get_session()
    try:
        if call.data == "adm_add_mission":
            msg = bot.send_message(call.message.chat.id, "Digite os dados da missão (Título, Recompensa AP, Link) separados por vírgula:")
            bot.register_next_step_handler(msg, process_add_mission)
        
        elif call.data == "adm_ban_user":
            msg = bot.send_message(call.message.chat.id, "Digite o Telegram ID do usuário para banir/desbanir:")
            bot.register_next_step_handler(msg, process_ban_user)

        elif call.data == "adm_view_packs":
            packs = session.query(CryptoPack).all()
            text = "📦 **Pacotes de Investimento:**\n\n"
            for p in packs: text += f"• {p.name}: R$ {p.price_brl:.2f}\n"
            bot.send_message(call.message.chat.id, text)

        elif call.data == "adm_manage_users":
            count = session.query(User).count()
            bot.send_message(call.message.chat.id, f"👥 Total de usuários: {count}")
    finally: session.close()

def process_add_mission(message):
    try:
        parts = message.text.split(",")
        title = parts[0].strip()
        reward = float(parts[1].strip())
        link = parts[2].strip()
        session = db_manager.get_session()
        session.add(Mission(title=title, reward_powercoin=reward, link=link))
        session.commit()
        session.close()
        bot.reply_to(message, "✅ Missão adicionada com sucesso!")
    except:
        bot.reply_to(message, "❌ Erro no formato. Use: Título, Recompensa, Link")

def process_ban_user(message):
    try:
        tid = int(message.text.strip())
        session = db_manager.get_session()
        user = session.query(User).filter_by(telegram_id=tid).first()
        if user:
            user.is_banned = not user.is_banned
            status = "BANIDO" if user.is_banned else "DESBANIDO"
            session.commit()
            bot.reply_to(message, f"✅ Usuário {tid} agora está {status}.")
        else:
            bot.reply_to(message, "❌ Usuário não encontrado.")
        session.close()
    except:
        bot.reply_to(message, "❌ ID inválido.")

# --- 8. EXECUTION ---
def run_bot():
    logger.info(f"🚀 {BOT_NAME} Bot starting...")
    while True:
        try:
            bot.remove_webhook()
            bot.polling(none_stop=True, interval=0, timeout=20)
        except Exception as e:
            logger.error(f"Bot Polling Error: {e}")
            time.sleep(5) # Espera antes de tentar reconectar

if __name__ == "__main__":
    threading.Thread(target=run_flask, daemon=True).start()
    run_bot()
