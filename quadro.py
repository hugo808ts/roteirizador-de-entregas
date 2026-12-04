"""Quadro de rotas: uma coluna por carro, cartões das unidades que se arrastam.

Arrastar (mouse ou dedo) para cima/baixo muda a ordem; para outra coluna troca de carro.
As setas fazem o mesmo sem arrastar. Cada mudança volta para o Python como um
"trigger" com a nova distribuição {id do carro: [ids das unidades]}; o app recalcula
os horários e redesenha o quadro.

Componente CCv2 inline (st.components.v2), sem dependências externas.
"""

from collections.abc import Callable

import streamlit as st

_HTML = """
<div class="quadro"></div>
"""

_CSS = """
.quadro { display: flex; gap: 12px; overflow-x: auto; padding-bottom: 6px;
  font-family: var(--st-font, sans-serif); color: var(--st-text-color); }
.coluna { flex: 1 0 260px; max-width: 340px; background: var(--st-secondary-background-color);
  border: 1px solid var(--st-border-color); border-radius: var(--st-base-radius, 8px); padding: 10px;
  display: flex; flex-direction: column; gap: 6px; }
.coluna.alvo { outline: 2px dashed var(--st-primary-color); outline-offset: -4px; }
.coluna.sem-carro { border-style: dashed; }
.topo { border-left: 6px solid var(--cor); padding-left: 8px; margin-bottom: 4px; }
.nome { font-weight: 700; font-size: 1.05rem; }
.info { font-size: .85rem; opacity: .8; line-height: 1.4; }
.uso { display: inline-block; font-size: .8rem; font-weight: 600; padding: 1px 8px; border-radius: 10px;
  background: color-mix(in srgb, var(--st-green-color, #059669) 20%, transparent); }
.uso.passou { background: color-mix(in srgb, var(--st-red-color, #DC2626) 25%, transparent); }
.lista { display: flex; flex-direction: column; gap: 6px; min-height: 48px; }
.vazio { font-size: .85rem; opacity: .6; text-align: center; padding: 12px 0; }
.cartao { touch-action: none; display: flex; align-items: center; gap: 8px; padding: 8px; cursor: grab; user-select: none;
  background: var(--st-background-color); border: 1px solid var(--st-border-color);
  border-radius: var(--st-base-radius, 8px); }
.cartao:active { cursor: grabbing; }
.cartao.arrastando { opacity: .55; box-shadow: 0 4px 14px #0005; }
.cartao.erro { border-color: var(--st-red-color, #DC2626); border-width: 2px; }
.num { flex: 0 0 26px; height: 26px; border-radius: 50%; background: var(--cor); color: #fff;
  display: flex; align-items: center; justify-content: center; font-weight: 700; font-size: .85rem; }
.texto { flex: 1; min-width: 0; }
.unidade { font-weight: 600; font-size: .92rem; white-space: nowrap; overflow: hidden; text-overflow: ellipsis; }
.hora { font-size: .82rem; opacity: .85; }
.hora.erro { color: var(--st-red-color, #DC2626); opacity: 1; font-weight: 600; }
.setas { display: flex; flex-direction: column; }
.mover { flex: 0 0 auto; width: 34px; padding: 2px; font-size: .9rem; cursor: pointer;
  color: var(--st-text-color); background: var(--st-secondary-background-color);
  border: 1px solid var(--st-border-color); border-radius: 6px; }
.setas button { border: none; background: none; color: var(--st-text-color); cursor: pointer;
  font-size: .75rem; line-height: 1; padding: 2px 4px; opacity: .6; }
.setas button:hover { opacity: 1; color: var(--st-primary-color); }
.setas button:disabled { visibility: hidden; }
"""

_JS = """
export default function (component) {
  const { data, parentElement, setTriggerValue } = component
  const raiz = parentElement.querySelector(".quadro")
  if (!raiz || !data) return

  // estado atual vindo do Python: {colunas: [{id, itens: [{uid}]}]}
  const distribuicao = () => {
    const out = {}
    raiz.querySelectorAll(".coluna").forEach((col) => {
      out[col.dataset.id] = [...col.querySelectorAll(".cartao")].map((c) => Number(c.dataset.uid))
    })
    return out
  }
  const enviar = () => setTriggerValue("mudou", distribuicao())
  const colunaEm = (x, y) => [...raiz.querySelectorAll(".coluna")].find((k) => {
    const r = k.getBoundingClientRect()
    return x >= r.left && x <= r.right && y >= r.top && y <= r.bottom
  })

  raiz.innerHTML = ""
  for (const col of data.colunas) {
    const el = document.createElement("div")
    el.className = "coluna" + (col.id === "sem" ? " sem-carro" : "")
    el.dataset.id = col.id
    el.style.setProperty("--cor", col.cor)
    const uso = col.uso ? `<span class="uso ${col.passou ? "passou" : ""}">${col.uso}</span>` : ""
    el.innerHTML = `
      <div class="topo"><div class="nome">${col.nome}</div>
        <div class="info">${col.info || ""}</div>${uso}</div>
      <div class="lista"></div>`
    const lista = el.querySelector(".lista")
    if (!col.itens.length) lista.innerHTML = `<div class="vazio">Arraste uma unidade para cá</div>`
    col.itens.forEach((it, i) => {
      const c = document.createElement("div")
      c.className = "cartao" + (it.erro ? " erro" : "")
      c.dataset.uid = it.uid
      c.title = it.dica || ""
      c.innerHTML = `
        <div class="num">${col.id === "sem" ? "?" : i + 1}</div>
        <div class="texto"><div class="unidade">${it.nome}</div>
          <div class="hora ${it.erro ? "erro" : ""}">${it.hora || ""}</div></div>
        <select class="mover" aria-label="Mover para outro carro" title="Mover para outro carro">
          <option value="">⇄</option>
          ${data.colunas.filter((k) => k.id !== col.id).map((k) => `<option value="${k.id}">${k.nome}</option>`).join("")}
        </select>
        <div class="setas"><button data-d="-1" ${i === 0 ? "disabled" : ""} aria-label="subir">▲</button>
          <button data-d="1" ${i === col.itens.length - 1 ? "disabled" : ""} aria-label="descer">▼</button></div>`
      const sel = c.querySelector(".mover")
      sel.onpointerdown = (e) => e.stopPropagation()
      sel.onchange = () => {
        const destino = raiz.querySelector(`.coluna[data-id="${sel.value}"] .lista`)
        if (!destino) return
        destino.querySelector(".vazio")?.remove()
        destino.appendChild(c)
        enviar()
      }
      c.querySelectorAll("button").forEach((b) => {
        b.onclick = (e) => {
          e.stopPropagation()
          const irmao = Number(b.dataset.d) < 0 ? c.previousElementSibling : c.nextElementSibling
          if (!irmao) return
          Number(b.dataset.d) < 0 ? lista.insertBefore(c, irmao) : lista.insertBefore(irmao, c)
          enviar()
        }
      })
      // arrastar com mouse ou dedo (pointer events; o drag nativo não funciona no toque)
      c.onpointerdown = (e) => {
        if (e.target.closest("button, select") || e.button > 0) return
        e.preventDefault()
        // Sem setPointerCapture: mover o cartão no DOM durante o arraste cancela a captura e o
        // navegador "solta" o cartão no 1º movimento. Mover e soltar são ouvidos na janela.
        let moveu = false
        const y0 = e.clientY, x0 = e.clientX
        const mover = (ev) => {
          if (!moveu && Math.hypot(ev.clientX - x0, ev.clientY - y0) < 6) return
          moveu = true
          c.classList.add("arrastando")
          const alvo = colunaEm(ev.clientX, ev.clientY)
          raiz.querySelectorAll(".coluna").forEach((k) => k.classList.toggle("alvo", k === alvo))
          if (!alvo) return
          const lst = alvo.querySelector(".lista")
          lst.querySelector(".vazio")?.remove()
          const depois = [...lst.querySelectorAll(".cartao:not(.arrastando)")]
            .find((k) => ev.clientY < k.getBoundingClientRect().top + k.offsetHeight / 2)
          depois ? lst.insertBefore(c, depois) : lst.appendChild(c)
        }
        let acabou = false
        const fim = () => {
          if (acabou) return
          acabou = true
          window.removeEventListener("pointermove", mover, true)
          window.removeEventListener("pointerup", fim, true)
          window.removeEventListener("pointercancel", fim, true)
          c.classList.remove("arrastando")
          raiz.querySelectorAll(".coluna").forEach((k) => k.classList.remove("alvo"))
          if (moveu) enviar()
        }
        window.addEventListener("pointermove", mover, true)
        window.addEventListener("pointerup", fim, true)
        window.addEventListener("pointercancel", fim, true)
      }
      lista.appendChild(c)
    })

    raiz.appendChild(el)
  }
}
"""

_QUADRO = st.components.v2.component("rotas_quadro", html=_HTML, css=_CSS, js=_JS)


def quadro_de_rotas(colunas: list[dict], *, key: str,
                    on_change: Callable[[], None] | None = None) -> dict[str, list[int]] | None:
    """Desenha o quadro. Devolve a nova distribuição quando o usuário mexe, senão None.

    colunas: [{id, nome, cor, info, uso, passou, itens: [{uid, nome, hora, erro, dica}]}].
    Use id "sem" para a coluna de unidades sem carro.
    """
    resultado = _QUADRO(data={"colunas": colunas}, key=key, on_mudou_change=on_change or (lambda: None))
    return resultado.mudou
