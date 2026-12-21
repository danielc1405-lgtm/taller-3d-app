import streamlit as st
from supabase import create_client, Client
import pandas as pd
import io
import uuid
import math
from PIL import Image

# ==========================================
# CONFIGURACIÓN DE PÁGINA Y ESTILOS MÓVIL
# ==========================================
st.set_page_config(
    page_title="3 Diego",
    page_icon="🦆",
    layout="centered",
    initial_sidebar_state="collapsed"
)

st.markdown("""
<style>
    .stButton > button {
        width: 100%;
        border-radius: 12px;
        height: 3em;
        font-weight: 700;
        font-size: 16px;
    }
    div[data-testid="metric-container"] {
        border: 1px solid rgba(128, 128, 128, 0.25);
        padding: 12px 16px;
        border-radius: 14px;
    }
    .stTabs [data-baseweb="tab-list"] {
        gap: 6px;
    }
    .stTabs [data-baseweb="tab"] {
        border-radius: 10px 10px 0px 0px;
        padding: 10px 14px;
        font-weight: 600;
    }
</style>
""", unsafe_allow_html=True)

# ==========================================
# CONEXIÓN A SUPABASE
# ==========================================
@st.cache_resource
def init_supabase() -> Client:
    url = st.secrets["SUPABASE_URL"]
    key = st.secrets["SUPABASE_KEY"]
    return create_client(url, key)

try:
    supabase = init_supabase()
except Exception:
    st.error("⚠️ Faltan las credenciales de Supabase en Streamlit Secrets (`SUPABASE_URL` y `SUPABASE_KEY`).")
    st.stop()

# ==========================================
# FUNCIONES DE DATOS
# ==========================================
def get_config():
    res = supabase.table("configuracion").select("*").eq("id", 1).execute()
    if res.data:
        cfg = res.data[0]
        if cfg.get("porcentaje_ahorro") is None:
            cfg["porcentaje_ahorro"] = 30.0
        return cfg
    return {
        "tarifa_luz_kwh": 3.20,
        "watts_impresora": 120.0,
        "desgaste_hora": 2.50,
        "porcentaje_merma": 10.0,
        "multiplicador_precio": 2.50,
        "porcentaje_ahorro": 30.0,
        "pin_papa": "1234"
    }

def get_inventario(tipo=None, solo_activos=True):
    query = supabase.table("inventario").select("*").order("created_at", desc=True)
    if tipo:
        query = query.eq("tipo", tipo)
    if solo_activos:
        query = query.eq("activo", True)
    return query.execute().data

def get_catalogo():
    return supabase.table("catalogo").select("*").order("created_at", desc=True).execute().data

def get_pedidos():
    return supabase.table("pedidos").select("*").order("created_at", desc=True).execute().data

def subir_imagen_supabase(uploaded_file) -> str:
    if uploaded_file is None:
        return None
    img = Image.open(uploaded_file)
    if img.mode in ("RGBA", "P"):
        img = img.convert("RGB")
    img.thumbnail((800, 800))
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=82)
    byte_im = buf.getvalue()

    file_name = f"modelo_{uuid.uuid4().hex}.jpg"
    supabase.storage.from_("catalogo_fotos").upload(
        path=file_name,
        file=byte_im,
        file_options={"content-type": "image/jpeg"}
    )
    return supabase.storage.from_("catalogo_fotos").get_public_url(file_name)

def _descontar_un_modelo(cat_id, cantidad_pedida, filamento_override_id=None):
    """Descuenta filamento e insumos de un solo modelo del catálogo."""
    if not cat_id:
        return
    cat_res = supabase.table("catalogo").select("*").eq("id", cat_id).execute().data
    if not cat_res:
        return
    modelo = cat_res[0]

    # 1. Descontar filamentos (prioriza si eligieron otro rollo en el pedido)
    if filamento_override_id:
        fil_res = supabase.table("inventario").select("*").eq("id", filamento_override_id).execute().data
        if fil_res:
            fil = fil_res[0]
            gramos_usar = float(modelo["gramos"]) * cantidad_pedida
            nueva_cant = max(0.0, float(fil["cantidad_actual"]) - gramos_usar)
            supabase.table("inventario").update({"cantidad_actual": nueva_cant}).eq("id", fil["id"]).execute()
    else:
        filamentos_lista = modelo.get("filamentos_json") or []
        if filamentos_lista:
            for fil_item in filamentos_lista:
                fil_id = fil_item.get("id")
                gramos_por_pieza = float(fil_item.get("gramos", 0))
                if fil_id and gramos_por_pieza > 0:
                    fil_res = supabase.table("inventario").select("*").eq("id", fil_id).execute().data
                    if fil_res:
                        fil = fil_res[0]
                        gramos_usar = gramos_por_pieza * cantidad_pedida
                        nueva_cant = max(0.0, float(fil["cantidad_actual"]) - gramos_usar)
                        supabase.table("inventario").update({"cantidad_actual": nueva_cant}).eq("id", fil["id"]).execute()
        elif modelo.get("filamento_id"):
            fil_res = supabase.table("inventario").select("*").eq("id", modelo["filamento_id"]).execute().data
            if fil_res:
                fil = fil_res[0]
                gramos_usar = float(modelo["gramos"]) * cantidad_pedida
                nueva_cant = max(0.0, float(fil["cantidad_actual"]) - gramos_usar)
                supabase.table("inventario").update({"cantidad_actual": nueva_cant}).eq("id", fil["id"]).execute()

        elif modelo.get("filamento_id"):
            fil_res = supabase.table("inventario").select("*").eq("id", modelo["filamento_id"]).execute().data
            if fil_res:
                fil = fil_res[0]
                gramos_usar = float(modelo["gramos"]) * cantidad_pedida
                nueva_cant = max(0.0, float(fil["cantidad_actual"]) - gramos_usar)
                supabase.table("inventario").update({"cantidad_actual": nueva_cant}).eq("id", fil["id"]).execute()


    # 2. Descontar múltiples insumos (formato JSONB)
    insumos_lista = modelo.get("insumos_json") or []
    if insumos_lista:
        for ins_item in insumos_lista:
            ins_id = ins_item.get("id")
            cant_por_pieza = float(ins_item.get("cantidad", 0))
            if ins_id and cant_por_pieza > 0:
                ins_res = supabase.table("inventario").select("*").eq("id", ins_id).execute().data
                if ins_res:
                    ins = ins_res[0]
                    pzas_usar = cant_por_pieza * cantidad_pedida
                    nueva_cant_ins = max(0.0, float(ins["cantidad_actual"]) - pzas_usar)
                    supabase.table("inventario").update({"cantidad_actual": nueva_cant_ins}).eq("id", ins["id"]).execute()
    elif modelo.get("insumo_id") and float(modelo.get("cantidad_insumo", 0)) > 0:
        ins_res = supabase.table("inventario").select("*").eq("id", modelo["insumo_id"]).execute().data
        if ins_res:
            ins = ins_res[0]
            pzas_usar = float(modelo["cantidad_insumo"]) * cantidad_pedida
            nueva_cant_ins = max(0.0, float(ins["cantidad_actual"]) - pzas_usar)
            supabase.table("inventario").update({"cantidad_actual": nueva_cant_ins}).eq("id", ins["id"]).execute()

def descontar_inventario_pedido(pedido):
    """Descuenta inventario de todos los artículos del pedido (soporta carrito multipieza y pedidos anteriores)."""
    if pedido.get("inventario_descontado"):
        return

    items_json = pedido.get("items_json") or []
    if items_json:
        for it in items_json:
            _descontar_un_modelo(
                it.get("catalogo_id"),
                int(it.get("cantidad", 1)),
                filamento_override_id=it.get("filamento_override_id")
            )

    else:
        _descontar_un_modelo(pedido.get("catalogo_id"), int(pedido.get("cantidad", 1)))

    supabase.table("pedidos").update({"inventario_descontado": True}).eq("id", pedido["id"]).execute()

def redondear_cinco(valor):
    return float(math.ceil(valor / 5.0) * 5)

# ==========================================
# ENCABEZADO PRINCIPAL
# ==========================================
st.title("🦆 3 Diego")
st.caption("Control de costos, catálogo y ventas")

config = get_config()

if "carrito_pedido" not in st.session_state:
    st.session_state["carrito_pedido"] = []

tab_calc, tab_cat, tab_ped, tab_dinero, tab_mat = st.tabs([
    "🧮 Cotizar / Crear",
    "🖼️ Catálogo",
    "📦 Pedidos",
    "💰 Mi Dinero",
    "🧵 Materiales"
])

# ==========================================
# PESTAÑA 1: COTIZAR Y CREAR ARTÍCULOS
# ==========================================
with tab_calc:
    st.subheader("¿Cuánto me cuesta hacerlo?")

    nombre_articulo_calc = st.text_input(
        "🏷️ Nombre del artículo:",
        placeholder="Ej. Clicker Quesito, Carita, Estrella..."
    )

    filamentos = get_inventario(tipo="Filamento")
    insumos = get_inventario(tipo="Insumo")

    opciones_fil = {}
    for f in filamentos:
        etiqueta = f"🧵 {f['nombre']} (${float(f['costo_unitario']):.2f}/g • Quedan {float(f['cantidad_actual']):.0f}g)"
        opciones_fil[etiqueta] = f

    seleccion_fil_labels = st.multiselect(
        "1️⃣ Elige tus filamentos (hasta 4 colores):",
        options=list(opciones_fil.keys()),
        max_selections=4,
        placeholder="Selecciona de 1 a 4 rollos (o déjalo vacío para ingreso manual)"
    )

    filamentos_elegidos_json = []
    gramos_pieza = 0.0
    costo_filamento = 0.0

    if seleccion_fil_labels:
        for lbl_fil in seleccion_fil_labels:
            obj_fil = opciones_fil[lbl_fil]
            cf_1, cf_2 = st.columns([3, 1])
            with cf_1:
                st.markdown(f"**🧵 {obj_fil['nombre']}** (`${float(obj_fil['costo_unitario']):.2f}/g`)")
            with cf_2:
                g_color = st.number_input(
                    "Gramos",
                    min_value=0.1,
                    value=10.0,
                    step=1.0,
                    key=f"gramos_fil_{obj_fil['id']}",
                    label_visibility="collapsed"
                )
            gramos_pieza += g_color
            costo_filamento += g_color * float(obj_fil["costo_unitario"])
            filamentos_elegidos_json.append({
                "id": obj_fil["id"],
                "nombre": obj_fil["nombre"],
                "gramos": round(g_color, 2),
                "costo_unitario": float(obj_fil["costo_unitario"])
            })
        st.info(f"🧵 **Total filamento:** {gramos_pieza:.1f}g  •  **Costo:** ${costo_filamento:.2f} MXN")
    else:
        col_f1, col_f2, col_f3 = st.columns(3)
        with col_f1:
            precio_rollo = st.number_input("Precio rollo ($)", min_value=50.0, value=350.0, step=10.0)
        with col_f2:
            peso_rollo = st.number_input("Peso rollo (g)", min_value=100.0, value=1000.0, step=100.0)
        with col_f3:
            gramos_pieza = st.number_input("Gramos figura", min_value=1.0, value=35.0, step=1.0)
        costo_gramo = precio_rollo / peso_rollo if peso_rollo > 0 else 0.35
        costo_filamento = gramos_pieza * costo_gramo

    st.write("⏱️ **Tiempo de impresión:**")
    c_h, c_m = st.columns(2)
    with c_h:
        horas_imp = st.number_input("Horas", min_value=0, max_value=72, value=1, step=1)
    with c_m:
        minutos_imp = st.number_input("Minutos", min_value=0, max_value=59, value=30, step=5)

    horas_totales = horas_imp + (minutos_imp / 60.0)


    # Múltiples Insumos Extra
    st.markdown("---")
    opciones_ins = {}
    for i in insumos:
        etiqueta_i = f"📎 {i['nombre']} (${float(i['costo_unitario']):.2f} c/u • Quedan {float(i['cantidad_actual']):.0f})"
        opciones_ins[etiqueta_i] = i

    seleccion_insumos_labels = st.multiselect(
        "2️⃣ ¿Qué accesorios extra lleva? (Puedes elegir varios):",
        options=list(opciones_ins.keys()),
        placeholder="Selecciona aros, interruptores, imanes..."
    )

    insumos_elegidos_json = []
    costo_insumos_inv = 0.0

    if seleccion_insumos_labels:
        for lbl_ins in seleccion_insumos_labels:
            obj_ins = opciones_ins[lbl_ins]
            ci_1, ci_2 = st.columns([3, 1])
            with ci_1:
                st.markdown(f"**{obj_ins['nombre']}** (`${float(obj_ins['costo_unitario']):.2f} c/u`)")
            with ci_2:
                cant_i = st.number_input(
                    "Cantidad",
                    min_value=1,
                    value=1,
                    step=1,
                    key=f"cant_ins_{obj_ins['id']}",
                    label_visibility="collapsed"
                )
            subtotal_i = cant_i * float(obj_ins["costo_unitario"])
            costo_insumos_inv += subtotal_i
            insumos_elegidos_json.append({
                "id": obj_ins["id"],
                "nombre": obj_ins["nombre"],
                "cantidad": cant_i,
                "costo_unitario": float(obj_ins["costo_unitario"])
            })

    costo_extra_manual = st.number_input("Otro gasto extra manual ($ MXN, ej. bolsita o pegamento)", min_value=0.0, value=0.0, step=1.0)
    costo_insumos = costo_insumos_inv + costo_extra_manual

        # Cálculos Financieros Reales
    kw_impresora = float(config["watts_impresora"]) / 1000.0

    costo_luz = kw_impresora * horas_totales * float(config["tarifa_luz_kwh"])
    costo_desgaste = horas_totales * float(config["desgaste_hora"])

    subtotal_operativo = costo_filamento + costo_luz + costo_desgaste
    costo_merma = subtotal_operativo * (float(config["porcentaje_merma"]) / 100.0)
    costo_real_total = round(subtotal_operativo + costo_merma + costo_insumos, 2)

    st.markdown("### 🔍 Radiografía de tu Costo Real")
    m1, m2, m3 = st.columns(3)
    m1.metric("🧵 Filamento", f"${costo_filamento:.2f}")
    m2.metric("⚡ Luz + Máquina", f"${(costo_luz + costo_desgaste):.2f}", help=f"Luz CFE: ${costo_luz:.2f} • Desgaste: ${costo_desgaste:.2f}")
    m3.metric("⚠️ Merma + Extras", f"${(costo_merma + costo_insumos):.2f}", help=f"Merma ({config['porcentaje_merma']}%): ${costo_merma:.2f} • Accesorios: ${costo_insumos:.2f}")

    st.error(f"🛑 **COSTO REAL DE FABRICACIÓN: ${costo_real_total:.2f} MXN**")

    st.markdown("### 🏷️ Elige tu Precio de Venta")
    precio_sugerido = redondear_cinco(max(costo_real_total * float(config["multiplicador_precio"]), costo_real_total + 10.0))
    min_slider = float(math.floor(costo_real_total))
    max_slider = float(max(precio_sugerido * 2.5, min_slider + 100.0))

    st.info(f"💡 **Precio Sugerido:** **${precio_sugerido:.0f} MXN**")

    precio_elegido = st.slider(
        "Desliza para ajustar el precio al que lo vas a vender ($ MXN):",
        min_value=min_slider,
        max_value=max_slider,
        value=float(precio_sugerido),
        step=5.0
    )

    utilidad_neta = round(precio_elegido - costo_real_total, 2)
    pct_ahorro_cfg = float(config.get("porcentaje_ahorro", 30.0))
    ahorro_pieza = round(max(0.0, utilidad_neta * (pct_ahorro_cfg / 100.0)), 2)
    libre_pieza = round(max(0.0, utilidad_neta - ahorro_pieza), 2)

    if utilidad_neta <= 0:
        st.warning(f"😬 Cuidado: Si lo vendes en **${precio_elegido:.0f}**, pierdes dinero (**${utilidad_neta:.2f}**).")
    elif utilidad_neta < costo_real_total * 0.5:
        st.warning(f"🟡 Ganancia baja: Te quedan **${utilidad_neta:.2f} MXN** (🐷 Ahorro: ${ahorro_pieza:.2f} • 🎉 Libre: ${libre_pieza:.2f}).")
    else:
        st.success(
            f"🎉 **¡Excelente! Ganancia total: ${utilidad_neta:.2f} MXN**\n\n"
            f"🐷 **Ahorro ({pct_ahorro_cfg:.0f}%):** ${ahorro_pieza:.2f}  •  💵 **Libre para gastar:** ${libre_pieza:.2f}"
        )

    # Guardar directamente al Catálogo (siempre visible)
    st.markdown("---")
    st.markdown("### 📸 Guardar este artículo en Mi Catálogo")
    with st.form("form_guardar_catalogo", clear_on_submit=True):
        foto_modelo = st.file_uploader("Toma una foto o súbela de tu galería (opcional)", type=["jpg", "jpeg", "png", "webp"])
        submitted_cat = st.form_submit_button("💾 Guardar en Catálogo", type="primary")

        if submitted_cat:
            if not nombre_articulo_calc.strip():
                st.error("Escribe arriba el **Nombre del artículo** antes de guardarlo.")
            else:
                with st.spinner("Guardando figura y subiendo foto..."):
                    url_foto = subir_imagen_supabase(foto_modelo)
                    data_cat = {
                        "nombre": nombre_articulo_calc.strip(),
                        "imagen_url": url_foto,
                        "filamento_id": filamentos_elegidos_json[0]["id"] if len(filamentos_elegidos_json) == 1 else None,
                        "filamentos_json": filamentos_elegidos_json,
                        "gramos": round(gramos_pieza, 2),
                        "horas_impresion": round(horas_totales, 2),
                        "insumos_json": insumos_elegidos_json,
                        "costo_extra_manual": costo_extra_manual,
                        "costo_total": costo_real_total,
                        "precio_venta": precio_elegido,
                        "utilidad": utilidad_neta
                    }
                    supabase.table("catalogo").insert(data_cat).execute()
                st.success(f"✅ ¡'{nombre_articulo_calc}' ya está en tu Catálogo y listo para pedidos!")
                st.rerun()

# ==========================================
# PESTAÑA 2: CATÁLOGO VISUAL (MODO CLIENTES)
# ==========================================
with tab_cat:
    st.subheader("🖼️ Mi Catálogo de Figuras")
    catalogo = get_catalogo()

    if not catalogo:
        st.info("Aún no tienes figuras guardadas. ¡Crea una en **🧮 Cotizar / Crear** y guárdala aquí con su foto!")
    else:
        busqueda = st.text_input("🔍 Buscar figura...", placeholder="Escribe el nombre...")
        modelos_filtrados = [m for m in catalogo if busqueda.lower() in m["nombre"].lower()]

        for idx in range(0, len(modelos_filtrados), 2):
            cols = st.columns(2)
            for col_i in range(2):
                if idx + col_i < len(modelos_filtrados):
                    item = modelos_filtrados[idx + col_i]
                    with cols[col_i]:
                        with st.container(border=True):
                            if item.get("imagen_url"):
                                st.image(item["imagen_url"], use_container_width=True)
                            else:
                                st.markdown("<div style='height:140px;background:#262730;border-radius:10px;display:flex;align-items:center;justify-content:center;font-size:40px;'>🧊</div>", unsafe_allow_html=True)

                            st.markdown(f"#### {item['nombre']}")
                            st.markdown(f"### 🏷️ **${float(item['precio_venta']):.0f} MXN**")

                            if st.button("🛒 Pedir", key=f"ped_btn_{item['id']}"):
                                st.session_state["modelo_preseleccionado"] = item
                                st.toast(f"Ve a 📦 Pedidos para agregar {item['nombre']} al carrito")

                            with st.expander("✏️ Editar / Borrar"):
                                nuevo_precio_cat = st.number_input(
                                    "Nuevo precio ($):",
                                    min_value=1.0,
                                    value=float(item["precio_venta"]),
                                    step=5.0,
                                    key=f"edit_p_{item['id']}"
                                )
                                if st.button("💾 Guardar precio", key=f"save_p_{item['id']}"):
                                    nueva_util = round(nuevo_precio_cat - float(item["costo_total"]), 2)
                                    supabase.table("catalogo").update({
                                        "precio_venta": nuevo_precio_cat,
                                        "utilidad": nueva_util
                                    }).eq("id", item["id"]).execute()
                                    st.rerun()

                                st.markdown("---")
                                nueva_foto_cat = st.file_uploader(
                                    "📸 Agregar o cambiar foto:",
                                    type=["jpg", "jpeg", "png", "webp"],
                                    key=f"edit_img_{item['id']}"
                                )
                                if nueva_foto_cat is not None:
                                    if st.button("💾 Guardar foto", key=f"save_img_{item['id']}"):
                                        with st.spinner("Subiendo foto..."):
                                            url_nueva = subir_imagen_supabase(nueva_foto_cat)
                                            supabase.table("catalogo").update({
                                                "imagen_url": url_nueva
                                            }).eq("id", item["id"]).execute()
                                        st.rerun()

                                if item.get("imagen_url"):
                                    if st.button("🚫 Quitar foto", key=f"rm_img_{item['id']}"):
                                        supabase.table("catalogo").update({
                                            "imagen_url": None
                                        }).eq("id", item["id"]).execute()
                                        st.rerun()

                                st.markdown("---")
                                if st.button("🗑️ Borrar figura", key=f"del_cat_{item['id']}"):
                                    supabase.table("catalogo").delete().eq("id", item["id"]).execute()
                                    st.rerun()


# ==========================================
# PESTAÑA 3: PEDIDOS (CARRITO MULTIPIEZA)
# ==========================================
with tab_ped:
    st.subheader("📦 Mis Pedidos")

    catalogo_lista = get_catalogo()
    pre_item = st.session_state.get("modelo_preseleccionado", None)
    expandir_nuevo = (pre_item is not None) or (len(st.session_state["carrito_pedido"]) > 0)

    with st.expander("➕ Anotar Nuevo Pedido (1 o varias figuras)", expanded=expandir_nuevo):
        st.markdown("**1️⃣ Agrega las figuras al pedido:**")

        opciones_modelos = {}
        default_idx = 0
        for idx_m, m in enumerate(catalogo_lista):
            lbl = f"{m['nombre']} (${float(m['precio_venta']):.0f} c/u)"
            opciones_modelos[lbl] = m
            if pre_item and pre_item["id"] == m["id"]:
                default_idx = idx_m
        opciones_modelos["✍️ Figura personalizada / Otra"] = None

        sel_mod_lbl = st.selectbox("Figura:", list(opciones_modelos.keys()), index=default_idx, key="ped_modelo_sel")
        mod_obj = opciones_modelos[sel_mod_lbl]

        c_p1, c_p2 = st.columns(2)
        with c_p1:
            cantidad_ped = st.number_input("Cantidad", min_value=1, value=1, step=1, key="ped_cant")
        with c_p2:
            color_notas = st.text_input("Color / Notas (opcional)", key="ped_notas")

                filamento_override_id = None
        if mod_obj:
            costo_unit_default = float(mod_obj["costo_total"])
            precio_unit_default = float(mod_obj["precio_venta"])
            nombre_final_mod = mod_obj["nombre"]

            # Selector opcional para cambiar de filamento y ajustar el costo real
            fils_inv = get_inventario(tipo="Filamento")
            ops_fil_ped = {"Usar el filamento original del catálogo": None}
            for f_inv in fils_inv:
                ops_fil_ped[f"🧵 {f_inv['nombre']} (${float(f_inv['costo_unitario']):.2f}/g)"] = f_inv

            sel_fil_ped = st.selectbox(
                "¿Lo vas a imprimir con otro filamento? (Opcional):",
                list(ops_fil_ped.keys()),
                key="ped_fil_override"
            )
            fil_ov_obj = ops_fil_ped[sel_fil_ped]

            if fil_ov_obj:
                filamento_override_id = fil_ov_obj["id"]
                gramos_mod = float(mod_obj.get("gramos", 0))
                # Calcular diferencia de costo del filamento + merma
                costo_fil_orig = 0.0
                fils_json_mod = mod_obj.get("filamentos_json") or []
                if fils_json_mod:
                    costo_fil_orig = sum(float(x.get("gramos", 0)) * float(x.get("costo_unitario", 0)) for x in fils_json_mod)
                elif mod_obj.get("filamento_id"):
                    f_orig = next((x for x in fils_inv if x["id"] == mod_obj["filamento_id"]), None)
                    if f_orig:
                        costo_fil_orig = gramos_mod * float(f_orig["costo_unitario"])

                costo_fil_nuevo = gramos_mod * float(fil_ov_obj["costo_unitario"])
                factor_merma = 1.0 + (float(config.get("porcentaje_merma", 10.0)) / 100.0)
                if costo_fil_orig > 0:
                    costo_unit_default = round(max(1.0, costo_unit_default + (costo_fil_nuevo - costo_fil_orig) * factor_merma), 2)
                st.caption(f"🔄 Costo ajustado con {fil_ov_obj['nombre']}: **${costo_unit_default:.2f}** por pieza")
        else:
            nombre_final_mod = st.text_input("Nombre de la figura personalizada", value="Figura 3D", key="ped_pers_nom")
            cp_m1, cp_m2 = st.columns(2)
            with cp_m1:
                costo_unit_default = st.number_input("Costo estimado ($)", min_value=1.0, value=10.0, key="ped_pers_cos")
            with cp_m2:
                precio_unit_default = st.number_input("Precio de venta ($)", min_value=1.0, value=25.0, key="ped_pers_pre")

        if st.button("➕ Agregar figura a este pedido", key="btn_add_cart"):
            nota_final = color_notas.strip()
            if filamento_override_id and not nota_final:
                nota_final = fil_ov_obj["nombre"]
            st.session_state["carrito_pedido"].append({
                "catalogo_id": mod_obj["id"] if mod_obj else None,
                "nombre": nombre_final_mod.strip(),
                "cantidad": int(cantidad_ped),
                "pagadas": 0,
                "costo_unit": float(costo_unit_default),
                "precio_unit": float(precio_unit_default),
                "filamento_override_id": filamento_override_id,
                "notas": nota_final
            })

            if "modelo_preseleccionado" in st.session_state:
                del st.session_state["modelo_preseleccionado"]
            st.rerun()

        # Mostrar carrito actual
        carrito = st.session_state["carrito_pedido"]
        if carrito:
            st.markdown("---")
            st.markdown("**🛒 Artículos en este pedido:**")
            total_piezas_cart = 0
            total_precio_cart = 0.0
            total_costo_cart = 0.0

            for idx_c, item_c in enumerate(carrito):
                sub_p = item_c["cantidad"] * item_c["precio_unit"]
                sub_c = item_c["cantidad"] * item_c["costo_unit"]
                total_piezas_cart += item_c["cantidad"]
                total_precio_cart += sub_p
                total_costo_cart += sub_c

                cc1, cc2 = st.columns([4, 1])
                with cc1:
                    nota_c = f" ({item_c['notas']})" if item_c["notas"] else ""
                    st.markdown(f"• **{item_c['cantidad']}x {item_c['nombre']}**{nota_c} — **${sub_p:.0f}**")
                with cc2:
                    if st.button("❌", key=f"rm_cart_{idx_c}"):
                        st.session_state["carrito_pedido"].pop(idx_c)
                        st.rerun()

            st.info(f"📦 **{total_piezas_cart} piezas**  •  💵 **Total a cobrar: ${total_precio_cart:.0f} MXN**")

            st.markdown("**2️⃣ Datos del cliente y pago:**")
            cliente_nombre = st.text_input("Nombre del cliente (amigo, familiar, escuela)", key="ped_cliente")

            estatus_pago_init = st.radio(
                "¿Cómo va el pago?",
                ["Debe todo", "Anticipo", "Pagado"],
                horizontal=True,
                key="ped_est_pago"
            )

            anticipo_monto = 0.0
            if estatus_pago_init == "Anticipo":
                anticipo_monto = st.number_input(
                    "¿Cuánto te dio de anticipo? ($)",
                    min_value=0.0,
                    max_value=float(total_precio_cart),
                    value=0.0,
                    step=5.0,
                    key="ped_anticipo"
                )

            if st.button("🚀 Guardar Pedido Completo", type="primary", key="btn_save_ped"):
                if not cliente_nombre.strip():
                    st.error("Escribe el nombre del cliente.")
                else:
                    if estatus_pago_init == "Pagado":
                        pagado_final = total_precio_cart
                    elif estatus_pago_init == "Anticipo":
                        pagado_final = min(anticipo_monto, total_precio_cart)
                    else:
                        pagado_final = 0.0

                    resumen_nombres = ", ".join([f"{it['cantidad']}x {it['nombre']}" for it in carrito])
                    notas_unidas = " | ".join([it["notas"] for it in carrito if it["notas"]])

                    nuevo_ped = {
                        "cliente": cliente_nombre.strip(),
                        "catalogo_id": carrito[0]["catalogo_id"] if len(carrito) == 1 else None,
                        "modelo_nombre": resumen_nombres,
                        "cantidad": total_piezas_cart,
                        "color_notas": notas_unidas,
                        "items_json": carrito,
                        "estatus": "Pendiente",
                        "inventario_descontado": False,
                        "corte_hecho": False,
                        "costo_total_pedido": round(total_costo_cart, 2),
                        "precio_total_pedido": round(total_precio_cart, 2),
                        "monto_pagado": round(pagado_final, 2),
                        "estatus_pago": estatus_pago_init
                    }
                    supabase.table("pedidos").insert(nuevo_ped).execute()
                    st.session_state["carrito_pedido"] = []
                    st.success("✅ ¡Pedido guardado!")
                    st.rerun()
        else:
            st.caption("Agrega al menos una figura arriba para armar el pedido.")

    st.markdown("---")
    filtro_est = st.selectbox("Filtrar pedidos:", ["Activos (Por hacer / entregar)", "Todos", "Entregados"])
    pedidos = get_pedidos()

    if filtro_est == "Activos (Por hacer / entregar)":
        pedidos_mostrar = [p for p in pedidos if p["estatus"] != "Entregado"]
    elif filtro_est == "Entregados":
        pedidos_mostrar = [p for p in pedidos if p["estatus"] == "Entregado"]
    else:
        pedidos_mostrar = pedidos

    if not pedidos_mostrar:
        st.info("No hay pedidos en esta lista.")
    else:
        iconos_estatus = {
            "Pendiente": "🟡 Pendiente",
            "Imprimiendo": "🔵 Imprimiendo",
            "Listo": "🟢 Listo",
            "Entregado": "✅ Entregado"
        }
        lista_estados = ["Pendiente", "Imprimiendo", "Listo", "Entregado"]

        for p in pedidos_mostrar:
            deuda = float(p["precio_total_pedido"]) - float(p["monto_pagado"])
            with st.container(border=True):
                c_top1, c_top2 = st.columns([2, 1])
                with c_top1:
                    st.markdown(f"### Pedido #{p['id']} • 👤 {p['cliente']}")
                    items_p = p.get("items_json") or []
                    if items_p:
                        for it in items_p:
                            n_it = f" ({it['notas']})" if it.get("notas") else ""
                            pag_it = int(it.get("pagadas", 0))
                            cant_it = int(it["cantidad"])
                            if pag_it >= cant_it:
                                estado_it = " ✅"
                            elif pag_it > 0:
                                estado_it = f" *(Pagó {pag_it}, faltan {cant_it - pag_it})*"
                            else:
                                estado_it = ""
                            st.markdown(f"• **{cant_it}x {it['nombre']}**{n_it}{estado_it}")

                            st.markdown(f"• **{it['cantidad']}x {it['nombre']}**{n_it}")
                    else:
                        notas_txt = f" ({p['color_notas']})" if p.get("color_notas") else ""
                        st.markdown(f"**{p['cantidad']}x {p['modelo_nombre']}**{notas_txt}")
                with c_top2:
                    st.markdown(f"**{iconos_estatus.get(p['estatus'], p['estatus'])}**")
                    if deuda <= 0:
                        st.success(f"Pagado (${float(p['precio_total_pedido']):.0f}) ✅")
                    else:
                        st.error(f"Debe: ${deuda:.0f}")

                idx_actual = lista_estados.index(p["estatus"]) if p["estatus"] in lista_estados else 0
                nuevo_est = st.selectbox(
                    "Cambiar avance:",
                    lista_estados,
                    index=idx_actual,
                    key=f"est_{p['id']}"
                )
                if nuevo_est != p["estatus"]:
                    supabase.table("pedidos").update({"estatus": nuevo_est}).eq("id", p["id"]).execute()
                    if nuevo_est in ["Imprimiendo", "Listo", "Entregado"] and not p.get("inventario_descontado"):
                        descontar_inventario_pedido(p)
                        st.toast("📉 Se descontó el material y accesorios del inventario")
                    st.rerun()

                                if deuda > 0:
                    with st.expander("💳 Registrar pago parcial (por partida o monto)"):
                        items_p_edit = p.get("items_json") or []
                        if items_p_edit:
                            st.caption("Marca cuántas piezas te acaba de pagar de cada artículo:")
                            abono_partidas = 0.0
                            nuevos_items = []
                            for idx_it, it in enumerate(items_p_edit):
                                cant_it = int(it["cantidad"])
                                pag_prev = int(it.get("pagadas", 0))
                                faltan_it = max(0, cant_it - pag_prev)
                                item_copia = dict(it)

                                if faltan_it > 0:
                                    ci_p1, ci_p2 = st.columns([3, 1])
                                    with ci_p1:
                                        st.markdown(f"**{it['nombre']}** *(faltan {faltan_it} • ${float(it['precio_unit']):.0f} c/u)*")
                                    with ci_p2:
                                        paga_ahora = st.number_input(
                                            "Paga",
                                            min_value=0,
                                            max_value=faltan_it,
                                            value=0,
                                            step=1,
                                            key=f"paga_it_{p['id']}_{idx_it}",
                                            label_visibility="collapsed"
                                        )
                                    abono_partidas += paga_ahora * float(it["precio_unit"])
                                    item_copia["pagadas"] = pag_prev + paga_ahora
                                nuevos_items.append(item_copia)

                            if abono_partidas > 0:
                                st.info(f"💰 Abono calculado: **${abono_partidas:.0f} MXN**")
                                if st.button("💾 Guardar pago de partidas", key=f"save_parc_it_{p['id']}"):
                                    nuevo_pagado = min(float(p["precio_total_pedido"]), float(p["monto_pagado"]) + abono_partidas)
                                    nuevo_est_pago = "Pagado" if nuevo_pagado >= float(p["precio_total_pedido"]) else "Anticipo"
                                    supabase.table("pedidos").update({
                                        "monto_pagado": round(nuevo_pagado, 2),
                                        "estatus_pago": nuevo_est_pago,
                                        "items_json": nuevos_items
                                    }).eq("id", p["id"]).execute()
                                    st.rerun()

                        st.markdown("---")
                        abono_manual = st.number_input(
                            "O ingresa un abono libre ($ MXN):",
                            min_value=0.0,
                            max_value=float(deuda),
                            value=0.0,
                            step=5.0,
                            key=f"abono_man_{p['id']}"
                        )
                        if abono_manual > 0:
                            if st.button(f"💵 Registrar abono de ${abono_manual:.0f}", key=f"save_abono_{p['id']}"):
                                nuevo_pagado = min(float(p["precio_total_pedido"]), float(p["monto_pagado"]) + abono_manual)
                                nuevo_est_pago = "Pagado" if nuevo_pagado >= float(p["precio_total_pedido"]) else "Anticipo"
                                supabase.table("pedidos").update({
                                    "monto_pagado": round(nuevo_pagado, 2),
                                    "estatus_pago": nuevo_est_pago
                                }).eq("id", p["id"]).execute()
                                st.rerun()

                cb1, cb2 = st.columns([2, 1])
                with cb1:
                    if deuda > 0:
                        if st.button(f"💵 Marcar liquidado (+${deuda:.0f})", key=f"pay_{p['id']}"):
                            items_liq = []
                            for it in (p.get("items_json") or []):
                                it_c = dict(it)
                                it_c["pagadas"] = int(it["cantidad"])
                                items_liq.append(it_c)
                            update_liq = {
                                "monto_pagado": float(p["precio_total_pedido"]),
                                "estatus_pago": "Pagado"
                            }
                            if items_liq:
                                update_liq["items_json"] = items_liq
                            supabase.table("pedidos").update(update_liq).eq("id", p["id"]).execute()
                            st.rerun()
                with cb2:
                    if st.button("🗑️ Cancelar", key=f"del_ped_{p['id']}"):
                        supabase.table("pedidos").delete().eq("id", p["id"]).execute()
                        st.rerun()


# ==========================================
# PESTAÑA 4: MI DINERO, CORTE Y ZONA PAPÁ
# ==========================================
with tab_dinero:
    st.subheader("💰 Mi Alcancía y Cuentas")
    todos_pedidos = get_pedidos()

    total_cobrado = sum(float(p["monto_pagado"]) for p in todos_pedidos)
    total_por_cobrar = sum(max(0.0, float(p["precio_total_pedido"]) - float(p["monto_pagado"])) for p in todos_pedidos)

    costo_pedidos_pagados = sum(
        min(float(p["monto_pagado"]), float(p["costo_total_pedido"]))
        for p in todos_pedidos
    )
    ganancia_neta_total = max(0.0, total_cobrado - costo_pedidos_pagados)

    pct_ahorro = float(config.get("porcentaje_ahorro", 30.0))
    fondo_ahorro = ganancia_neta_total * (pct_ahorro / 100.0)
    dinero_libre = ganancia_neta_total - fondo_ahorro

    row1_c1, row1_c2 = st.columns(2)
    row1_c1.metric("🏦 Total Cobrado", f"${total_cobrado:.0f}")
    row1_c2.metric("🔄 Fondo Material/Luz", f"${costo_pedidos_pagados:.0f}", help="Dinero acumulado para reponer rollos, accesorios, luz y máquina")

    row2_c1, row2_c2 = st.columns(2)
    row2_c1.metric(f"🐷 Mi Ahorro ({pct_ahorro:.0f}%)", f"${fondo_ahorro:.0f}", help="Ahorro acumulado para metas grandes")
    row2_c2.metric("🎉 Libre para Gastar", f"${dinero_libre:.0f}", help="¡Lo que puedes usar libremente!")

    # ==========================================
    # NUEVO APARTADO: CORTE Y RETENCIONES POR PEDIDO
    # ==========================================
    st.markdown("---")
    st.markdown("### 🧾 Corte y Retenciones por Pedido")
    st.caption("Aquí ves exactamente cuánto retener de producción, cuánto va a ahorro y cuánto le queda libre en cada pedido pagado.")

    pedidos_pagados = [p for p in todos_pedidos if float(p["monto_pagado"]) >= float(p["precio_total_pedido"]) and float(p["precio_total_pedido"]) > 0]
    pendientes_corte = [p for p in pedidos_pagados if not p.get("corte_hecho")]
    ya_cortados = [p for p in pedidos_pagados if p.get("corte_hecho")]

    if not pendientes_corte:
        st.success("✅ Están al corriente: no hay pedidos pagados pendientes de hacer corte.")
    else:
        sum_retener = sum(float(p["costo_total_pedido"]) for p in pendientes_corte)
        sum_venta = sum(float(p["precio_total_pedido"]) for p in pendientes_corte)
        sum_gan = max(0.0, sum_venta - sum_retener)
        sum_ahorro = sum_gan * (pct_ahorro / 100.0)
        sum_libre = sum_gan - sum_ahorro

        st.warning(
            f"📌 **Pendiente de repartir ({len(pendientes_corte)} pedido(s)):**\n\n"
            f"🔄 **Retener producción:** ${sum_retener:.2f}  •  "
            f"🐷 **Apartar ahorro:** ${sum_ahorro:.2f}  •  "
            f"🎉 **Libre para Diego:** ${sum_libre:.2f}"
        )

        for p in pendientes_corte:
            venta_p = float(p["precio_total_pedido"])
            costo_p = float(p["costo_total_pedido"])
            gan_p = max(0.0, venta_p - costo_p)
            ahorro_p = gan_p * (pct_ahorro / 100.0)
            libre_p = gan_p - ahorro_p

            with st.container(border=True):
                st.markdown(f"**Pedido #{p['id']} — 👤 {p['cliente']}** ({p['cantidad']} pzas)")
                items_p = p.get("items_json") or []
                if items_p:
                    filas_desglose = []
                    for it in items_p:
                        c_tot = it["cantidad"] * float(it["costo_unit"])
                        v_tot = it["cantidad"] * float(it["precio_unit"])
                        g_tot = max(0.0, v_tot - c_tot)
                        ah_tot = g_tot * (pct_ahorro / 100.0)
                        li_tot = g_tot - ah_tot
                        filas_desglose.append({
                            "Cant": it["cantidad"],
                            "Artículo": it["nombre"],
                            "Costo Prod": f"${c_tot:.2f}",
                            "Venta": f"${v_tot:.2f}",
                            "Ahorro": f"${ah_tot:.2f}",
                            "Utilidad": f"${li_tot:.2f}"
                        })
                    st.dataframe(pd.DataFrame(filas_desglose), use_container_width=True, hide_index=True)
                else:
                    st.caption(f"{p['cantidad']}x {p['modelo_nombre']}")

                mc1, mc2, mc3, mc4 = st.columns(4)
                mc1.metric("Venta", f"${venta_p:.2f}")
                mc2.metric("Retener Prod.", f"${costo_p:.2f}")
                mc3.metric("Ahorro", f"${ahorro_p:.2f}")
                mc4.metric("Utilidad", f"${libre_p:.2f}")

                if st.button(f"✅ Marcar Corte Hecho (Pedido #{p['id']})", key=f"corte_ok_{p['id']}"):
                    supabase.table("pedidos").update({"corte_hecho": True}).eq("id", p["id"]).execute()
                    st.rerun()

    if ya_cortados:
        with st.expander(f"📜 Historial de cortes ya realizados ({len(ya_cortados)})"):
            filas_hist = []
            for p in ya_cortados:
                v_p = float(p["precio_total_pedido"])
                c_p = float(p["costo_total_pedido"])
                g_p = max(0.0, v_p - c_p)
                filas_hist.append({
                    "Pedido": f"#{p['id']}",
                    "Cliente": p["cliente"],
                    "Pzas": p["cantidad"],
                    "Artículos": p["modelo_nombre"],
                    "Costo Prod": f"${c_p:.2f}",
                    "Venta": f"${v_p:.2f}",
                    "Ahorro": f"${g_p * (pct_ahorro / 100.0):.2f}",
                    "Utilidad": f"${g_p * (1 - pct_ahorro / 100.0):.2f}"
                })
            st.dataframe(pd.DataFrame(filas_hist), use_container_width=True, hide_index=True)

    st.markdown("---")
    st.markdown(f"### 📒 ¿Quién me debe dinero? (Total: **${total_por_cobrar:.0f} MXN**)")
    deudores = [p for p in todos_pedidos if (float(p["precio_total_pedido"]) - float(p["monto_pagado"])) > 0]

    if not deudores:
        st.success("🎉 ¡Nadie te debe dinero ahorita!")
    else:
        for d in deudores:
            falta = float(d["precio_total_pedido"]) - float(d["monto_pagado"])
            col_d1, col_d2 = st.columns([2, 1])
            with col_d1:
                st.markdown(f"**Pedido #{d['id']} • 👤 {d['cliente']}** — {d['modelo_nombre']} *(Pagó ${float(d['monto_pagado']):.0f} de ${float(d['precio_total_pedido']):.0f})*")
            with col_d2:
                if st.button(f"Cobrar ${falta:.0f}", key=f"cob_deuda_{d['id']}"):
                    supabase.table("pedidos").update({
                        "monto_pagado": float(d["precio_total_pedido"]),
                        "estatus_pago": "Pagado"
                    }).eq("id", d["id"]).execute()
                    st.rerun()

    st.markdown("---")
    with st.expander("⚙️ Zona de Papá (Tarifas, Ahorro y Respaldo)"):
        pin_ingresado = st.text_input("Ingresa el PIN de Administrador:", type="password")
        if pin_ingresado == str(config["pin_papa"]):
            st.success("Acceso concedido")
            with st.form("form_config_papa"):
                c_cfg1, c_cfg2 = st.columns(2)
                with c_cfg1:
                    new_luz = st.number_input("Tarifa Luz CFE ($/kWh)", value=float(config["tarifa_luz_kwh"]), step=0.10)
                    new_watts = st.number_input("Consumo Impresora (Watts)", value=float(config["watts_impresora"]), step=10.0)
                    new_desgaste = st.number_input("Desgaste Impresora ($/hora)", value=float(config["desgaste_hora"]), step=0.50)
                    new_ahorro = st.number_input("Porcentaje de Ahorro (%)", min_value=0.0, max_value=100.0, value=float(config.get("porcentaje_ahorro", 30.0)), step=5.0)
                with c_cfg2:
                    new_merma = st.number_input("Porcentaje Merma/Fallas (%)", value=float(config["porcentaje_merma"]), step=1.0)
                    new_mult = st.number_input("Multiplicador Precio Sugerido", value=float(config["multiplicador_precio"]), step=0.10)
                    new_pin = st.text_input("Cambiar PIN", value=str(config["pin_papa"]))

                if st.form_submit_button("💾 Guardar Configuración"):
                    supabase.table("configuracion").update({
                        "tarifa_luz_kwh": new_luz,
                        "watts_impresora": new_watts,
                        "desgaste_hora": new_desgaste,
                        "porcentaje_merma": new_merma,
                        "multiplicador_precio": new_mult,
                        "porcentaje_ahorro": new_ahorro,
                        "pin_papa": new_pin
                    }).eq("id", 1).execute()
                    st.success("Configuración actualizada.")
                    st.rerun()

            st.markdown("#### 📥 Descargar Respaldo en Excel")
            buffer_excel = io.BytesIO()
            with pd.ExcelWriter(buffer_excel, engine="openpyxl") as writer:
                pd.DataFrame(todos_pedidos).to_excel(writer, sheet_name="Pedidos", index=False)
                pd.DataFrame(get_catalogo()).to_excel(writer, sheet_name="Catalogo", index=False)
                pd.DataFrame(get_inventario(solo_activos=False)).to_excel(writer, sheet_name="Inventario", index=False)

            st.download_button(
                label="📊 Descargar Excel Completo",
                data=buffer_excel.getvalue(),
                file_name="respaldo_3_diego.xlsx",
                mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
            )
        elif pin_ingresado != "":
            st.error("PIN incorrecto")

# ==========================================
# PESTAÑA 5: INVENTARIO DE MATERIALES
# ==========================================
with tab_mat:
    st.subheader("🧵 Mis Filamentos e Insumos")

    with st.expander("➕ Registrar Compra de Material Nuevo"):
        tipo_mat = st.radio("¿Qué compraste?", ["Filamento", "Insumo"], horizontal=True)

        with st.form("form_nuevo_material", clear_on_submit=True):
            nombre_mat = st.text_input("Nombre / Marca (ej. PLA+ Conjure, Aros Llavero, Switches)")

            cm1, cm2 = st.columns(2)
            with cm1:
                cant_mat = st.number_input(
                    "Cantidad (gramos si es rollo, o piezas si es insumo)",
                    min_value=1.0,
                    value=1000.0 if tipo_mat == "Filamento" else 50.0,
                    step=10.0
                )
            with cm2:
                costo_mat = st.number_input("¿Cuánto costó todo el rollo/paquete? ($ MXN)", min_value=1.0, value=300.0, step=10.0)

            cf1, cf2 = st.columns([2, 1])
            with cf1:
                foto_mat = st.file_uploader("📸 Foto del material (opcional)", type=["jpg", "jpeg", "png", "webp"])
            with cf2:
                if tipo_mat == "Filamento":
                    color_mat = st.color_picker("🎨 Color del filamento", value="#00B894")
                else:
                    color_mat = None

            if st.form_submit_button("💾 Agregar al Inventario"):
                if not nombre_mat.strip():
                    st.error("Ponle nombre al material.")
                else:
                    with st.spinner("Guardando material..."):
                        url_foto_mat = subir_imagen_supabase(foto_mat) if foto_mat else None
                        unidad_str = "g" if tipo_mat == "Filamento" else "pza"
                        costo_u = round(costo_mat / cant_mat, 4)
                        supabase.table("inventario").insert({
                            "tipo": tipo_mat,
                            "nombre": nombre_mat.strip(),
                            "unidad": unidad_str,
                            "cantidad_inicial": cant_mat,
                            "cantidad_actual": cant_mat,
                            "costo_compra": costo_mat,
                            "costo_unitario": costo_u,
                            "imagen_url": url_foto_mat,
                            "color_hex": color_mat,
                            "activo": True
                        }).execute()
                    st.success(f"✅ Agregado: {nombre_mat} (${costo_u:.2f}/{unidad_str})")
                    st.rerun()

    st.markdown("### 📦 Existencias Actuales")
    inv_actual = get_inventario(solo_activos=True)

    if not inv_actual:
        st.info("Aún no has registrado rollos ni insumos. ¡Agrega tu primer rollo arriba!")
    else:
        for item in inv_actual:
            inicial = float(item["cantidad_inicial"])
            actual = float(item["cantidad_actual"])
            porcentaje = min(1.0, max(0.0, actual / inicial)) if inicial > 0 else 0.0
            icono = "🧵" if item["tipo"] == "Filamento" else "📎"

            with st.container(border=True):
                ci_img, ci_info, ci_btn = st.columns([1, 3, 1])

                with ci_img:
                    if item.get("imagen_url"):
                        st.image(item["imagen_url"], use_container_width=True)
                    elif item.get("color_hex"):
                        st.markdown(
                            f"<div style='width:100%;height:70px;background-color:{item['color_hex']};"
                            f"border-radius:10px;border:2px solid #CBD5E1;'></div>",
                            unsafe_allow_html=True
                        )
                    else:
                        st.markdown(
                            f"<div style='width:100%;height:70px;background-color:#262730;"
                            f"border-radius:10px;display:flex;align-items:center;justify-content:center;font-size:28px;'>{icono}</div>",
                            unsafe_allow_html=True
                        )

                with ci_info:
                    badge_color = ""
                    if item.get("color_hex"):
                        badge_color = (
                            f" <span style='display:inline-block;width:14px;height:14px;"
                            f"background-color:{item['color_hex']};border-radius:50%;"
                            f"border:1px solid #FFF;vertical-align:middle;margin-left:6px;'></span>"
                        )
                    st.markdown(f"**{icono} {item['nombre']}**{badge_color}", unsafe_allow_html=True)
                    st.caption(f"Costo: **${float(item['costo_unitario']):.2f} / {item['unidad']}** (Costó ${float(item['costo_compra']):.0f})")
                    st.progress(porcentaje, text=f"Quedan {actual:.0f} {item['unidad']} de {inicial:.0f} {item['unidad']} ({porcentaje*100:.0f}%)")
                    if porcentaje <= 0.15:
                        st.warning("⚠️ ¡Ya queda poquito! Hay que pedir más.")

                with ci_btn:
                    if st.button("🗑️ Se acabó", key=f"arch_inv_{item['id']}"):
                        supabase.table("inventario").update({"activo": False}).eq("id", item["id"]).execute()
                        st.rerun()

                # Ajuste manual de inventario (Agregar o Quitar)
                with st.expander("✏️ Ajustar cantidad"):
                    paso_ajuste = 10.0 if item["tipo"] == "Filamento" else 1.0
                    cant_ajuste = st.number_input(
                        f"Cantidad a agregar o quitar ({item['unidad']}):",
                        min_value=1.0,
                        value=paso_ajuste,
                        step=paso_ajuste,
                        key=f"num_aj_{item['id']}"
                    )
                    ca1, ca2 = st.columns(2)
                    with ca1:
                        if st.button("➕ Agregar", key=f"add_inv_{item['id']}"):
                            nueva_cant = actual + cant_ajuste
                            nuevo_inicial = max(inicial, nueva_cant)
                            supabase.table("inventario").update({
                                "cantidad_actual": nueva_cant,
                                "cantidad_inicial": nuevo_inicial
                            }).eq("id", item["id"]).execute()
                            st.rerun()
                    with ca2:
                        if st.button("➖ Quitar", key=f"sub_inv_{item['id']}"):
                            nueva_cant = max(0.0, actual - cant_ajuste)
                            supabase.table("inventario").update({
                                "cantidad_actual": nueva_cant
                            }).eq("id", item["id"]).execute()
                            st.rerun()
