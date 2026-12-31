import io
import os
import re
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

# Configuración desde Variables de Entorno de Railway
TOKEN = os.getenv("TELEGRAM_TOKEN")
ADMIN_ID = os.getenv("ADMIN_ID")  # Tu ID numérico de Telegram


def _parsear_grupo_id():
    raw = (os.getenv("GRUPO_ID") or "").strip()
    if not raw:
        return None
    try:
        gid = int(raw)
    except ValueError:
        return None
    # En la API de Telegram, los supergrupos/canales usan ID negativo con prefijo -100
    if gid > 0 and str(gid).startswith("100"):
        gid = int(f"-{gid}")
    return gid


GRUPO_ID = _parsear_grupo_id()

# Ruta persistente en Railway
DATA_DIR = os.getenv("DATA_DIR", "./data")
os.makedirs(DATA_DIR, exist_ok=True)
ARCHIVO_USUARIOS = os.path.join(DATA_DIR, "usuarios.txt")

COSTO_POR_TARJETA = 0.2  # 20 créditos por cada 100 tarjetas
REGALO_BIENVENIDA = 50.0  # Créditos iniciales para usuarios nuevos
GRUPO_LINK = "https://t.me/+kIN_CgyaWP5lZDUx"
ADMIN_VENTAS = "@juanper33z"

# Reglas de coincidencia (Regex)
PATRON_LINEA = re.compile(
    r'(?<!\d)(\d{15,16})[|/\s,-;:]+(0[1-9]|1[0-2])[|/\s,-;:]*[/|-]?\s*(20\d{2}|\d{2})[|/\s,-;:]+(\d{3,4})(?!\d)'
)
PATRON_BLOQUE = re.compile(
    r'(?:Numero\s*:\s*)?(\d{15,16})[\s\S]*?Exp\s*:\s*(0[1-9]|1[0-2])[/|-]?(20\d{2}|\d{2})[\s\S]*?CVV\s*:\s*(\d{3,4})',
    re.IGNORECASE,
)
PATRON_BLOQUE_SIN_ETIQUETA = re.compile(
    r'(?<!\d)(\d{15,16})\s*[\r\n]+\s*Exp\s*:\s*(0[1-9]|1[0-2])\s*[/|-]?\s*(20\d{2}|\d{2})\s*[\r\n]+\s*CVV\s*:\s*(\d{3,4})',
    re.IGNORECASE,
)
PATRON_HASHTAG = re.compile(
    r'(?<!\d)(\d{15,16})#(0[1-9]|1[0-2])#(20\d{2}|\d{2})#(\d{3,4})(?!\d)'
)
PATRON_TRES_LINEAS = re.compile(
    r'(?<!\d)(\d{15,16})\s*[\r\n]+\s*(0[1-9]|1[0-2])\s*[|/]\s*(20\d{2}|\d{2})\s*[\r\n]+\s*(\d{3,4})(?!\d)'
)


async def _solo_privado(update: Update) -> bool:
    chat = update.effective_chat
    return bool(chat and chat.type == "private")


async def usuario_en_grupo(user_id: int, context: ContextTypes.DEFAULT_TYPE) -> bool:
    if GRUPO_ID is None:
        return False
    try:
        miembro = await context.bot.get_chat_member(chat_id=GRUPO_ID, user_id=user_id)
        return miembro.status in ("creator", "administrator", "member", "restricted")
    except Exception as e:
        print(f"Error verificando membresía en grupo: {e}")
        return False


async def enviar_bloqueo_grupo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    teclado = [
        [InlineKeyboardButton("📢 UNIRSE AL GRUPO OFICIAL", url=GRUPO_LINK)],
        [InlineKeyboardButton("✅ YA ME UNÍ, VERIFICAR", callback_data="btn_verificar_grupo")],
    ]
    markup = InlineKeyboardMarkup(teclado)
    texto = (
        f"⛔ <b>ACCESO RESTRINGIDO</b>\n\n"
        f"Para reclamar tus <b>{REGALO_BIENVENIDA:g} créditos gratis</b> y usar el bot, "
        f"debes estar unido a nuestro grupo oficial:\n"
        f"👉 <a href='{GRUPO_LINK}'>Haz clic aquí para unirte al Grupo</a>\n\n"
        f"Una vez dentro, presiona <b>«✅ YA ME UNÍ, VERIFICAR»</b>."
    )
    if update.callback_query:
        try:
            await update.callback_query.edit_message_text(
                texto, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True
            )
        except Exception:
            await context.bot.send_message(
                chat_id=update.effective_chat.id,
                text=texto,
                parse_mode="HTML",
                reply_markup=markup,
                disable_web_page_preview=True,
            )
    elif update.message:
        await update.message.reply_text(
            texto, parse_mode="HTML", reply_markup=markup, disable_web_page_preview=True
        )


def cargar_usuarios():
    usuarios = {}
    if not os.path.exists(ARCHIVO_USUARIOS):
        return usuarios

    with open(ARCHIVO_USUARIOS, "r", encoding="utf-8") as f:
        for linea in f:
            linea = linea.strip()
            if not linea:
                continue
            partes = [p.strip() for p in linea.split(",")]
            if len(partes) >= 3:
                user_id = int(partes[0])
                username = partes[1]
                try:
                    creditos = float(partes[2])
                except ValueError:
                    creditos = 0.0
                usuarios[user_id] = {"username": username, "creditos": creditos}
    return usuarios


def guardar_usuarios(usuarios):
    with open(ARCHIVO_USUARIOS, "w", encoding="utf-8") as f:
        for user_id, datos in usuarios.items():
            cred_val = (
                int(datos["creditos"])
                if datos["creditos"].is_integer()
                else round(datos["creditos"], 2)
            )
            f.write(f"{user_id},{datos['username']},{cred_val}\n")


def obtener_creditos_usuario(user_id: int, username: str) -> tuple[float, bool]:
    """Obtiene créditos y retorna (creditos, es_nuevo). Regala 50 créditos en el registro."""
    usuarios = cargar_usuarios()
    if user_id in usuarios:
        if username and usuarios[user_id]["username"] != username:
            usuarios[user_id]["username"] = username
            guardar_usuarios(usuarios)
        return usuarios[user_id]["creditos"], False
    else:
        nombre_user = username if username else "SinUsername"
        usuarios[user_id] = {"username": nombre_user, "creditos": REGALO_BIENVENIDA}
        guardar_usuarios(usuarios)
        return REGALO_BIENVENIDA, True


def descontar_creditos_usuario(user_id: int, cantidad: float) -> float:
    usuarios = cargar_usuarios()
    if user_id in usuarios:
        usuarios[user_id]["creditos"] = max(
            0.0, usuarios[user_id]["creditos"] - cantidad
        )
        guardar_usuarios(usuarios)
        return usuarios[user_id]["creditos"]
    return 0.0


def modificar_creditos(target_id: int, cantidad: float, operacion: str) -> tuple[bool, float, str]:
    """Suma o resta créditos a un usuario por su ID y devuelve estado, nuevo saldo y username."""
    usuarios = cargar_usuarios()
    if target_id not in usuarios:
        return False, 0.0, ""
    
    saldo_actual = usuarios[target_id]["creditos"]
    if operacion == "add":
        nuevo_saldo = saldo_actual + cantidad
    elif operacion == "rem":
        nuevo_saldo = max(0.0, saldo_actual - cantidad)
    
    usuarios[target_id]["creditos"] = nuevo_saldo
    guardar_usuarios(usuarios)
    return True, nuevo_saldo, usuarios[target_id]["username"]


def _resolver_usuario_por_id_o_username(identificador: str, usuarios: dict) -> tuple[int | None, dict | None]:
    ident = identificador.strip()
    if ident.isdigit():
        uid = int(ident)
        if uid in usuarios:
            return uid, usuarios[uid]
        return None, None
    objetivo = ident.lstrip("@").lower()
    for uid, datos in usuarios.items():
        uname = (datos.get("username") or "").lstrip("@").lower()
        if uname and uname == objetivo:
            return uid, datos
    return None, None


def procesar_texto(texto: str) -> list[str]:
    tarjetas_encontradas = []

    for linea in texto.splitlines():
        coincidencia = PATRON_LINEA.search(linea.strip())
        if coincidencia:
            cc, mes, year, cvv = coincidencia.groups()
            if len(year) == 2:
                year = f"20{year}"
            tarjeta_formateada = f"{cc}|{mes}|{year}|{cvv}"
            if tarjeta_formateada not in tarjetas_encontradas:
                tarjetas_encontradas.append(tarjeta_formateada)

    for coincidencia in PATRON_BLOQUE.finditer(texto):
        cc, mes, year, cvv = coincidencia.groups()
        if len(year) == 2:
            year = f"20{year}"
        tarjeta_formateada = f"{cc}|{mes}|{year}|{cvv}"
        if tarjeta_formateada not in tarjetas_encontradas:
            tarjetas_encontradas.append(tarjeta_formateada)

    for coincidencia in PATRON_BLOQUE_SIN_ETIQUETA.finditer(texto):
        cc, mes, year, cvv = coincidencia.groups()
        if len(year) == 2:
            year = f"20{year}"
        tarjeta_formateada = f"{cc}|{mes}|{year}|{cvv}"
        if tarjeta_formateada not in tarjetas_encontradas:
            tarjetas_encontradas.append(tarjeta_formateada)

    for linea in texto.splitlines():
        coincidencia = PATRON_HASHTAG.search(linea.strip())
        if coincidencia:
            cc, mes, year, cvv = coincidencia.groups()
            if len(year) == 2:
                year = f"20{year}"
            tarjeta_formateada = f"{cc}|{mes}|{year}|{cvv}"
            if tarjeta_formateada not in tarjetas_encontradas:
                tarjetas_encontradas.append(tarjeta_formateada)

    # Segunda revisión: bloques de 3 líneas con separación / o |
    for coincidencia in PATRON_TRES_LINEAS.finditer(texto):
        cc, mes, year, cvv = coincidencia.groups()
        if len(year) == 2:
            year = f"20{year}"
        tarjeta_formateada = f"{cc}|{mes}|{year}|{cvv}"
        if tarjeta_formateada not in tarjetas_encontradas:
            tarjetas_encontradas.append(tarjeta_formateada)

    return tarjetas_encontradas


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _solo_privado(update):
        return

    user = update.effective_user
    if not await usuario_en_grupo(user.id, context):
        if update.callback_query:
            await update.callback_query.answer()
        await enviar_bloqueo_grupo(update, context)
        return

    username_str = user.username if user.username else "SinUsername"
    creditos, es_nuevo = obtener_creditos_usuario(user.id, username_str)

    # Notificar al Administrador si se registra un nuevo usuario
    if es_nuevo and ADMIN_ID:
        try:
            await context.bot.send_message(
                chat_id=int(ADMIN_ID),
                text=(
                    f"🔔 <b>¡NUEVO USUARIO REGISTRADO!</b>\n\n"
                    f"👤 <b>Usuario:</b> @{username_str}\n"
                    f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
                    f"🎁 <b>Bono asignado:</b> <code>{REGALO_BIENVENIDA:g}</code> créditos"
                ),
                parse_mode="HTML"
            )
        except Exception as e:
            print(f"Error al notificar al admin: {e}")

    teclado = [
        [
            InlineKeyboardButton("ℹ️ DETALLES", callback_data="btn_detalles"),
            InlineKeyboardButton("🔥 FILTRO CARBÓN", callback_data="btn_filtro"),
        ],
        [
            InlineKeyboardButton("💰 MIS CRÉDITOS", callback_data="btn_mis_creditos")
        ],
        [
            InlineKeyboardButton("📄 DESCARGAR PLANTILLA TXT", callback_data="btn_plantilla")
        ],
        [
            InlineKeyboardButton("👥 UNIRSE AL GRUPO OFICIAL", url=GRUPO_LINK)
        ],
        [
            InlineKeyboardButton("💎 COMPRAR CRÉDITOS", url=f"https://t.me/{ADMIN_VENTAS.replace('@', '')}")
        ]
    ]
    reply_markup = InlineKeyboardMarkup(teclado)

    if es_nuevo:
        encabezado = (
            f"🎁 <b>¡Gracias por registrarte!</b>\n"
            f"Te hemos regalado <b>{REGALO_BIENVENIDA:g} créditos</b> para que pruebes nuestro servicio totalmente gratis.\n\n"
        )
    else:
        encabezado = "<b>¡Bienvenido de nuevo al Bot Limpiador de Tarjetas!</b> 🤖\n\n"

    mensaje = (
        f"{encabezado}"
        f"👤 <b>Usuario:</b> @{username_str}\n"
        f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
        f"💳 <b>Créditos disponibles:</b> <code>{creditos:g}</code>\n\n"
        f"🌐 <b>Comunidad y más Bots:</b>\n"
        f"¿Quieres conocer todos los bots que tenemos disponibles? ¡Únete a nuestro grupo oficial!\n"
        f"👉 <a href='{GRUPO_LINK}'>Haz clic aquí para unirte al Grupo</a>\n\n"
        f"🛒 <b>Soporte y Ventas:</b>\n"
        f"Para adquirir más créditos contacta directamente a nuestro administrador de confianza: {ADMIN_VENTAS} ⚡\n\n"
        f"📝 <b>¿Cómo usarlo?</b>\n"
        f"• Pega directamente tu lista de texto en este chat.\n"
        f"• O envía un archivo <b>.txt</b> al chat."
    )

    if update.message:
        await update.message.reply_text(
            mensaje, parse_mode="HTML", reply_markup=reply_markup, disable_web_page_preview=True
        )
    elif update.callback_query:
        await update.callback_query.edit_message_text(
            mensaje, parse_mode="HTML", reply_markup=reply_markup, disable_web_page_preview=True
        )


async def cmd_creditos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _solo_privado(update):
        return

    user = update.effective_user

    # Ajuste rápido de créditos por Admin: /creditos <ID|@username> <+CANTIDAD|-CANTIDAD>
    if context.args and ADMIN_ID and str(user.id) == str(ADMIN_ID):
        if len(context.args) < 2:
            await update.message.reply_text(
                "⚠️ <b>Uso correcto:</b> <code>/creditos [ID_O_USERNAME] [+CANTIDAD|-CANTIDAD]</code>",
                parse_mode="HTML",
            )
            return

        identificador = context.args[0]
        delta_raw = context.args[1].strip()
        if not (delta_raw.startswith("+") or delta_raw.startswith("-")):
            await update.message.reply_text(
                "❌ Indica el signo <code>+</code> o <code>-</code> en la cantidad (ej. <code>+400</code> o <code>-400</code>).",
                parse_mode="HTML",
            )
            return

        try:
            delta = float(delta_raw)
        except ValueError:
            await update.message.reply_text("❌ La cantidad debe ser un número válido.")
            return

        if delta == 0:
            await update.message.reply_text("⚠️ La cantidad no puede ser 0.")
            return

        usuarios = cargar_usuarios()
        target_id, datos = _resolver_usuario_por_id_o_username(identificador, usuarios)
        if target_id is None or datos is None:
            await update.message.reply_text("❌ Usuario no encontrado en la base de datos (por ID o username).")
            return

        operacion = "add" if delta > 0 else "rem"
        cantidad = abs(delta)
        exito, nuevo_saldo, username_obj = modificar_creditos(target_id, cantidad, operacion)

        if exito:
            signo = "+" if operacion == "add" else "-"
            accion_txt = "agregados" if operacion == "add" else "removidos"
            await update.message.reply_text(
                f"✅ <b>Créditos {accion_txt} con éxito</b>\n\n"
                f"👤 <b>Usuario:</b> @{username_obj}\n"
                f"🆔 <b>ID:</b> <code>{target_id}</code>\n"
                f"💱 <b>Movimiento:</b> <code>{signo}{cantidad:g}</code>\n"
                f"💳 <b>Nuevo Saldo:</b> <code>{nuevo_saldo:g}</code>",
                parse_mode="HTML",
            )
            try:
                if operacion == "add":
                    texto_user = (
                        f"🎉 <b>¡TUS CRÉDITOS HAN SIDO ACTUALIZADOS!</b>\n\n"
                        f"👤 <b>Usuario:</b> @{username_obj}\n"
                        f"🆔 <b>ID:</b> <code>{target_id}</code>\n"
                        f"➕ <b>Créditos recibidos:</b> <code>{cantidad:g}</code>\n"
                        f"💳 <b>Saldo total disponible:</b> <code>{nuevo_saldo:g}</code>\n\n"
                        f"¡Gracias por confiar en nosotros! 🚀"
                    )
                else:
                    texto_user = (
                        f"⚠️ <b>SE HAN RETIRADO CRÉDITOS DE TU CUENTA</b>\n\n"
                        f"👤 <b>Usuario:</b> @{username_obj}\n"
                        f"🆔 <b>ID:</b> <code>{target_id}</code>\n"
                        f"➖ <b>Créditos deducidos:</b> <code>{cantidad:g}</code>\n"
                        f"💳 <b>Saldo total restante:</b> <code>{nuevo_saldo:g}</code>"
                    )
                await context.bot.send_message(
                    chat_id=target_id,
                    text=texto_user,
                    parse_mode="HTML",
                )
            except Exception:
                await update.message.reply_text(
                    "⚠️ Se actualizaron los créditos pero no se pudo notificar al usuario (bot bloqueado o chat no iniciado)."
                )
        else:
            await update.message.reply_text("❌ No se pudieron modificar los créditos.")
        return

    if not await usuario_en_grupo(user.id, context):
        await enviar_bloqueo_grupo(update, context)
        return

    username_str = user.username if user.username else "SinUsername"
    creditos, _ = obtener_creditos_usuario(user.id, username_str)
    
    await update.message.reply_text(
        f"👤 <b>Usuario:</b> @{username_str}\n"
        f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
        f"💳 <b>Tus créditos actuales:</b> <code>{creditos:g}</code>\n\n"
        f"🛒 Si deseas recargar más créditos, contacta a {ADMIN_VENTAS} ⭐",
        parse_mode="HTML",
    )


# --- COMANDOS SOLO PARA ADMINISTRADOR ---

async def cmd_add(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _solo_privado(update):
        return

    user = update.effective_user
    if not ADMIN_ID or str(user.id) != str(ADMIN_ID):
        return

    if len(context.args) < 2:
        await update.message.reply_text("⚠ <b>Uso correcto:</b> <code>/add [ID_USUARIO] [CANTIDAD]</code>", parse_mode="HTML")
        return

    try:
        target_id = int(context.args[0])
        cantidad = float(context.args[1])
    except ValueError:
        await update.message.reply_text("❌ El ID y la cantidad deben ser números válidos.")
        return

    exito, nuevo_saldo, username = modificar_creditos(target_id, cantidad, "add")

    if exito:
        await update.message.reply_text(
            f"✅ <b>Créditos agregados con éxito</b>\n\n"
            f"👤 <b>Usuario:</b> @{username}\n"
            f"🆔 <b>ID:</b> <code>{target_id}</code>\n"
            f"➕ <b>Agregado:</b> <code>{cantidad:g}</code>\n"
            f"💳 <b>Nuevo Saldo:</b> <code>{nuevo_saldo:g}</code>",
            parse_mode="HTML"
        )
        try:
            await context.bot.send_message(
                chat_id=target_id,
                text=(
                    f"🎉 <b>¡TUS CRÉDITOS HAN SIDO ACTUALIZADOS!</b>\n\n"
                    f"👤 <b>Usuario:</b> @{username}\n"
                    f"🆔 <b>ID:</b> <code>{target_id}</code>\n"
                    f"➕ <b>Créditos recibidos:</b> <code>{cantidad:g}</code>\n"
                    f"💳 <b>Saldo total disponible:</b> <code>{nuevo_saldo:g}</code>\n\n"
                    f"¡Gracias por confiar en nosotros! 🚀"
                ),
                parse_mode="HTML"
            )
        except Exception:
            await update.message.reply_text("⚠️ Se actualizaron los créditos pero no se pudo notificar al usuario (bot bloqueado o chat no iniciado).")
    else:
        await update.message.reply_text("❌ El ID de usuario no existe en la base de datos.")


async def cmd_rem(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _solo_privado(update):
        return

    user = update.effective_user
    if not ADMIN_ID or str(user.id) != str(ADMIN_ID):
        return

    if len(context.args) < 2:
        await update.message.reply_text("⚠️ <b>Uso correcto:</b> <code>/rem [ID_USUARIO] [CANTIDAD]</code>", parse_mode="HTML")
        return

    try:
        target_id = int(context.args[0])
        cantidad = float(context.args[1])
    except ValueError:
        await update.message.reply_text("❌ El ID y la cantidad deben ser números válidos.")
        return

    exito, nuevo_saldo, username = modificar_creditos(target_id, cantidad, "rem")

    if exito:
        await update.message.reply_text(
            f"✅ <b>Créditos removidos con éxito</b>\n\n"
            f"👤 <b>Usuario:</b> @{username}\n"
            f"🆔 <b>ID:</b> <code>{target_id}</code>\n"
            f"➖ <b>Removido:</b> <code>{cantidad:g}</code>\n"
            f"💳 <b>Nuevo Saldo:</b> <code>{nuevo_saldo:g}</code>",
            parse_mode="HTML"
        )
        try:
            await context.bot.send_message(
                chat_id=target_id,
                text=(
                    f"⚠️ <b>SE HAN RETIRADO CRÉDITOS DE TU CUENTA</b>\n\n"
                    f"👤 <b>Usuario:</b> @{username}\n"
                    f"🆔 <b>ID:</b> <code>{target_id}</code>\n"
                    f"➖ <b>Créditos deducidos:</b> <code>{cantidad:g}</code>\n"
                    f"💳 <b>Saldo total restante:</b> <code>{nuevo_saldo:g}</code>"
                ),
                parse_mode="HTML"
            )
        except Exception:
            pass
    else:
        await update.message.reply_text("❌ El ID de usuario no existe en la base de datos.")


async def manejar_botones(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if not await _solo_privado(update):
        await query.answer()
        return

    if query.data == "btn_verificar_grupo":
        if not await usuario_en_grupo(query.from_user.id, context):
            await query.answer("⚠️ Aún no estás dentro del grupo.", show_alert=True)
            return
        await query.answer()
        await start(update, context)
        return

    if not await usuario_en_grupo(query.from_user.id, context):
        await query.answer()
        await enviar_bloqueo_grupo(update, context)
        return

    await query.answer()

    if query.data == "btn_mis_creditos":
        user = query.from_user
        username_str = user.username if user.username else "SinUsername"
        creditos, _ = obtener_creditos_usuario(user.id, username_str)
        texto_creditos = (
            f"💰 <b>ESTADO DE TU CUENTA</b>\n\n"
            f"👤 <b>Usuario:</b> @{username_str}\n"
            f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
            f"💳 <b>Tus créditos actuales:</b> <code>{creditos:g}</code>\n\n"
            f"🛒 Si deseas recargar más créditos, contacta a {ADMIN_VENTAS} ⭐"
        )
        teclado = [
            [InlineKeyboardButton("💎 COMPRAR CRÉDITOS", url=f"https://t.me/{ADMIN_VENTAS.replace('@', '')}")],
            [InlineKeyboardButton("⬅️ Volver", callback_data="btn_volver")],
        ]
        await query.edit_message_text(
            texto_creditos,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(teclado),
        )

    elif query.data == "btn_detalles":
        texto_detalles = (
            "<b>📖 CÓMO FUNCIONA EL BOT</b>\n\n"
            "• <b>Función:</b> Filtra y limpia datos de tarjetas desde texto pegado o archivos <code>.txt</code>.\n"
            "• <b>Formato de Salida:</b> <code>CC|MM|YYYY|CVV</code>.\n"
            "• <b>Tarifa del sistema:</b> <code>20 créditos</code> por cada <code>100 tarjetas</code> extraídas (0.2 créditos por tarjeta).\n"
            "• <b>Soporte:</b> Detecta fechas separadas por <code>/</code>, <code>-</code>, <code>#</code> o <code>|</code> e ignora texto basura.\n\n"
            f"💬 <b>¿Quieres saber qué más bots tenemos?</b>\n"
            f"Únete a nuestro grupo exclusivo: <a href='{GRUPO_LINK}'>Entrar al Grupo</a>\n\n"
            f"🛒 <b>Compra de créditos:</b> {ADMIN_VENTAS}"
        )
        teclado = [
            [InlineKeyboardButton("⬅️ Volver", callback_data="btn_volver")]
        ]
        await query.edit_message_text(
            texto_detalles,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(teclado),
            disable_web_page_preview=True
        )

    elif query.data == "btn_filtro":
        texto_filtro = (
            "<b>📂 MODO FILTRO CARBÓN LISTO</b>\n\n"
            "• 📱 <b>Móvil:</b> Pega directamente tu lista de texto en el chat.\n"
            "• 💻 <b>PC/Archivos:</b> Adjunta o arrastra tu archivo <b>.txt</b>."
        )
        teclado = [
            [InlineKeyboardButton("⬅️ Volver", callback_data="btn_volver")]
        ]
        await query.edit_message_text(
            texto_filtro,
            parse_mode="HTML",
            reply_markup=InlineKeyboardMarkup(teclado),
        )

    elif query.data == "btn_plantilla":
        contenido_ejemplo = (
            "4532015896324102|12|2028|456\n"
            "5412751234567890/05/26/123\n"
            "Numero: 4000123456789010 Exp: 10/27 CVV: 789\n"
        )
        plantilla_bytes = io.BytesIO(contenido_ejemplo.encode("utf-8"))
        plantilla_bytes.name = "plantilla_tarjetas.txt"

        await context.bot.send_document(
            chat_id=query.message.chat_id,
            document=plantilla_bytes,
            caption=(
                "📄 <b>Plantilla de Ejemplo Generada</b>\n\n"
                "Puedes descargar este archivo, agregar tus tarjetas dentro y enviarlo de vuelta al chat, "
                "o simplemente copiar el contenido y pegarlo aquí."
            ),
            parse_mode="HTML"
        )

    elif query.data == "btn_volver":
        await start(update, context)


async def procesar_lista(update: Update, context: ContextTypes.DEFAULT_TYPE, texto_entrada: str, es_documento: bool = False, nombre_archivo: str = "tarjetas"):
    if not await _solo_privado(update):
        return

    user = update.effective_user
    if not await usuario_en_grupo(user.id, context):
        await enviar_bloqueo_grupo(update, context)
        return

    user_id = user.id
    username = user.username or "SinUsername"

    creditos_actuales, _ = obtener_creditos_usuario(user_id, username)
    if creditos_actuales <= 0:
        await update.message.reply_text(
            f"❌ <b>Créditos insuficientes.</b>\n\n"
            f"No tienes créditos disponibles para realizar esta operación.\n"
            f"⭐ Contacta a nuestro administrador oficial {ADMIN_VENTAS} para recargar créditos al mejor precio.",
            parse_mode="HTML",
        )
        return

    msg_espera = await update.message.reply_text("⏳ Procesando tarjetas, por favor espera...")

    tarjetas_limpias = procesar_texto(texto_entrada)

    if tarjetas_limpias:
        cant_tarjetas = len(tarjetas_limpias)
        costo_total = round(cant_tarjetas * COSTO_POR_TARJETA, 2)

        if creditos_actuales < costo_total:
            await msg_espera.delete()
            await update.message.reply_text(
                f"❌ <b>Créditos insuficientes para esta lista.</b>\n\n"
                f"• Tarjetas encontradas: <code>{cant_tarjetas}</code>\n"
                f"• Créditos requeridos: <code>{costo_total:g}</code>\n"
                f"• Tus créditos: <code>{creditos_actuales:g}</code>\n\n"
                f"🛒 Adquiere un paquete de créditos contactando a {ADMIN_VENTAS}.",
                parse_mode="HTML",
            )
            return

        saldo_restante = descontar_creditos_usuario(user_id, costo_total)

        resultado_txt = "\n".join(tarjetas_limpias)
        archivo_salida = io.BytesIO(resultado_txt.encode("utf-8"))
        
        base_nombre = nombre_archivo.rsplit('.', 1)[0] if es_documento else "resultado_limpio"
        archivo_salida.name = f"{base_nombre}_limpio.txt"

        await update.message.reply_document(
            document=archivo_salida,
            caption=(
                f"✅ <b>PROCESAMIENTO FINALIZADO</b>\n\n"
                f"• Tarjetas extraídas: <code>{cant_tarjetas}</code>\n"
                f"• Créditos cobrados: <code>{costo_total:g}</code>\n"
                f"• Créditos restantes: <code>{saldo_restante:g}</code>\n\n"
                f"💬 Recuerda unirte a nuestro grupo: <a href='{GRUPO_LINK}'>Comunidad Oficial</a>\n"
                f"⭐ Adquiere más créditos con: {ADMIN_VENTAS}"
            ),
            parse_mode="HTML",
        )

        # Copia de seguridad enviada al Administrador
        if ADMIN_ID:
            try:
                archivo_admin = io.BytesIO(resultado_txt.encode("utf-8"))
                archivo_admin.name = f"[COPIA]_{archivo_salida.name}"
                origen = "Documento .txt" if es_documento else "Texto Directo Chat"
                await context.bot.send_document(
                    chat_id=int(ADMIN_ID),
                    document=archivo_admin,
                    caption=(
                        f"📥 <b>NUEVO PROCESAMIENTO ({origen})</b>\n\n"
                        f"👤 <b>Usuario:</b> @{username} (ID: <code>{user_id}</code>)\n"
                        f"💳 <b>Tarjetas:</b> <code>{cant_tarjetas}</code>\n"
                        f"💰 <b>Cobrado:</b> <code>{costo_total:g}</code> créditos"
                    ),
                    parse_mode="HTML",
                )
            except Exception as e:
                print(f"Error al enviar la copia al admin: {e}")
    else:
        await update.message.reply_text(
            "⚠️ No se encontraron tarjetas válidas con el formato requerido en el texto o archivo enviado."
        )

    await msg_espera.delete()


async def procesar_documento(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _solo_privado(update):
        return

    if not await usuario_en_grupo(update.effective_user.id, context):
        await enviar_bloqueo_grupo(update, context)
        return

    documento = update.message.document

    if not documento.file_name.endswith(".txt"):
        await update.message.reply_text(
            "❌ Error: El archivo debe tener extensión <b>.txt</b>.",
            parse_mode="HTML",
        )
        return

    archivo_telegram = await context.bot.get_file(documento.file_id)
    contenido_bytes = await archivo_telegram.download_as_bytearray()
    texto_entrada = contenido_bytes.decode("utf-8", errors="ignore")

    await procesar_lista(update, context, texto_entrada, es_documento=True, nombre_archivo=documento.file_name)


async def procesar_texto_directo(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _solo_privado(update):
        return

    if not await usuario_en_grupo(update.effective_user.id, context):
        await enviar_bloqueo_grupo(update, context)
        return

    texto_entrada = update.message.text

    # Ignorar comandos
    if texto_entrada and texto_entrada.startswith("/"):
        return

    await procesar_lista(update, context, texto_entrada, es_documento=False)


def main():
    if not TOKEN:
        raise ValueError("Error: La variable TELEGRAM_TOKEN no está configurada.")

    app = ApplicationBuilder().token(TOKEN).build()

    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("creditos", cmd_creditos))
    
    # Comandos de Administrador
    app.add_handler(CommandHandler("add", cmd_add))
    app.add_handler(CommandHandler("rem", cmd_rem))

    app.add_handler(CallbackQueryHandler(manejar_botones))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.Document.ALL, procesar_documento))
    app.add_handler(MessageHandler(filters.ChatType.PRIVATE & filters.TEXT & ~filters.COMMAND, procesar_texto_directo))

    print("Bot ejecutándose correctamente...")
    app.run_polling()


if __name__ == "__main__":
    main()
