import asyncio
import logging
from telegram.error import NetworkError, TelegramError

logger = logging.getLogger(__name__)


def _resolver_usuario(usuarios: dict, identificador: str) -> int | None:
    ident = identificador.strip()
    if not ident:
        return None

    # 1. Buscar por ID numérico
    if ident.lstrip("-").isdigit():
        uid = int(ident)
        if uid in usuarios:
            return uid

    # 2. Buscar por username (con o sin @)
    objetivo = ident.lstrip("@").lower()
    for uid, datos in usuarios.items():
        username = (datos.get("username") or "").lstrip("@").lower()
        if username and username == objetivo:
            return uid

    return None


async def _enviar_seguro(bot, chat_id: int, texto: str, parse_mode: str = "HTML") -> bool:
    for intento in range(2):
        try:
            await bot.send_message(chat_id=chat_id, text=texto, parse_mode=parse_mode)
            return True
        except NetworkError as e:
            logger.warning(f"NetworkError enviando mensaje a {chat_id} (intento {intento + 1}): {e}")
            if intento == 0:
                await asyncio.sleep(1.5)
        except TelegramError as e:
            logger.error(f"TelegramError enviando mensaje a {chat_id}: {e}")
            return False
    return False


async def _responder_seguro(message, texto: str, parse_mode: str = "HTML") -> bool:
    for intento in range(2):
        try:
            await message.reply_text(texto, parse_mode=parse_mode)
            return True
        except NetworkError as e:
            logger.warning(f"NetworkError respondiendo mensaje (intento {intento + 1}): {e}")
            if intento == 0:
                await asyncio.sleep(1.5)
        except TelegramError as e:
            logger.error(f"TelegramError respondiendo mensaje: {e}")
            return False
    return False


async def _aplicar_ajuste_admin(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    identificador: str,
    operacion: str,
    cantidad: float,
):
    if cantidad <= 0:
        await _responder_seguro(update.message, "❌ La cantidad debe ser mayor que 0.")
        return

    usuarios = cargar_usuarios()
    target_id = _resolver_usuario(usuarios, identificador)
    if target_id is None:
        await _responder_seguro(
            update.message,
            f"❌ No se encontró el usuario <code>{identificador}</code> en <code>usuarios.txt</code>.",
        )
        return

    exito, nuevo_saldo, username = modificar_creditos(target_id, cantidad, operacion)
    if not exito:
        await _responder_seguro(update.message, "❌ El ID de usuario no existe en la base de datos.")
        return

    signo = "+" if operacion == "add" else "-"
    accion_admin = "agregados" if operacion == "add" else "removidos"
    logger.info(
        f"[ADMIN_CREDITOS] admin={update.effective_user.id} target={target_id} "
        f"@{username} {signo}{cantidad:g} -> saldo={nuevo_saldo:g}"
    )

    texto_admin = (
        f"✅ <b>Créditos {accion_admin} con éxito</b>\n\n"
        f"👤 <b>Usuario:</b> @{username}\n"
        f"🆔 <b>ID:</b> <code>{target_id}</code>\n"
        f"{'➕' if operacion == 'add' else '➖'} <b>Movimiento:</b> <code>{signo}{cantidad:g}</code>\n"
        f"💳 <b>Nuevo Saldo:</b> <code>{nuevo_saldo:g}</code>"
    )
    enviado_admin = await _responder_seguro(update.message, texto_admin)

    if operacion == "add":
        texto_user = (
            f"🎉 <b>¡TUS CRÉDITOS HAN SIDO ACTUALIZADOS!</b>\n\n"
            f"👤 <b>Usuario:</b> @{username}\n"
            f"🆔 <b>ID:</b> <code>{target_id}</code>\n"
            f"➕ <b>Créditos recibidos:</b> <code>{cantidad:g}</code>\n"
            f"💳 <b>Saldo total disponible:</b> <code>{nuevo_saldo:g}</code>\n\n"
            f"¡Gracias por confiar en nosotros! 🚀"
        )
    else:
        texto_user = (
            f"⚠️ <b>SE HAN RETIRADO CRÉDITOS DE TU CUENTA</b>\n\n"
            f"👤 <b>Usuario:</b> @{username}\n"
            f"🆔 <b>ID:</b> <code>{target_id}</code>\n"
            f"➖ <b>Créditos deducidos:</b> <code>{cantidad:g}</code>\n"
            f"💳 <b>Saldo total restante:</b> <code>{nuevo_saldo:g}</code>"
        )

    enviado_user = await _enviar_seguro(context.bot, target_id, texto_user)

    if not enviado_admin:
        await _enviar_seguro(
            context.bot,
            int(ADMIN_ID),
            f"⚠️ Cambio aplicado en disco ({signo}{cantidad:g} a <code>{target_id}</code>, "
            f"saldo <code>{nuevo_saldo:g}</code>), pero falló el reply directo.",
        )
    if not enviado_user:
        await _responder_seguro(
            update.message,
            "⚠️ Créditos guardados, pero no se pudo notificar al usuario (chat no iniciado, bloqueado o error de red).",
        )


async def cmd_creditos(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not await _solo_privado(update):
        return

    user = update.effective_user
    es_admin = bool(ADMIN_ID and str(user.id) == str(ADMIN_ID))

    # Modo administrador: /creditos <id_o_@username> +400 | -400
    if es_admin and context.args:
        if len(context.args) < 2:
            await _responder_seguro(
                update.message,
                "⚠️ <b>Uso correcto:</b> <code>/creditos [ID_o_@usuario] [+400|-400]</code>",
            )
            return

        identificador = context.args[0]
        monto_raw = context.args[1].strip()
        if not monto_raw.startswith(("+", "-")):
            await _responder_seguro(
                update.message,
                "⚠️ Debes indicar el signo: <code>/creditos 7970172273 +400</code> o <code>-400</code>.",
            )
            return

        try:
            cantidad = abs(float(monto_raw))
        except ValueError:
            await _responder_seguro(update.message, "❌ La cantidad debe ser un número válido.")
            return

        operacion = "add" if monto_raw.startswith("+") else "rem"
        await _aplicar_ajuste_admin(update, context, identificador, operacion, cantidad)
        return

    # Modo usuario normal
    if not await usuario_en_grupo(user.id, context):
        await enviar_bloqueo_grupo(update, context)
        return

    username_str = user.username if user.username else "SinUsername"
    creditos, _ = obtener_creditos_usuario(user.id, username_str)

    await _responder_seguro(
        update.message,
        f"👤 <b>Usuario:</b> @{username_str}\n"
        f"🆔 <b>ID:</b> <code>{user.id}</code>\n"
        f"💳 <b>Tus créditos actuales:</b> <code>{creditos:g}</code>\n\n"
        f"🛒 Si deseas recargar más créditos, contacta a {ADMIN_VENTAS} ⭐",
    )
