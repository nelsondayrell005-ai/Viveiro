"""Gerenciador de viveiro de mudas para Android e iOS (Flet + SQLite)."""
import os
import sqlite3
from datetime import date, datetime
from pathlib import Path

import flet as ft

# No celular, o Flet informa a pasta onde o app pode gravar dados permanentes.
ARQUIVO_BANCO = Path(os.getenv("FLET_APP_STORAGE_DATA") or Path(__file__).parent) / "viveiro.db"
ESTAGIOS = ["Semeadura", "Germinação", "Crescimento", "Rustificação", "Pronta para venda"]
TIPOS_MOVIMENTO = ["Entrada", "Venda", "Perda"]


# ---------------------------------------------------------------- Banco de dados
class Banco:
    def __init__(self, caminho=ARQUIVO_BANCO):
        self.con = sqlite3.connect(caminho)
        self.con.row_factory = sqlite3.Row
        self.con.execute("PRAGMA foreign_keys = ON")
        self.con.executescript("""
            CREATE TABLE IF NOT EXISTS lotes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                especie TEXT NOT NULL,
                canteiro TEXT NOT NULL DEFAULT '',
                estagio TEXT NOT NULL,
                data_plantio TEXT NOT NULL,
                quantidade INTEGER NOT NULL CHECK (quantidade >= 0),
                preco REAL NOT NULL CHECK (preco >= 0)
            );
            CREATE TABLE IF NOT EXISTS movimentos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                lote_id INTEGER NOT NULL REFERENCES lotes(id) ON DELETE CASCADE,
                data TEXT NOT NULL,
                tipo TEXT NOT NULL,
                quantidade INTEGER NOT NULL CHECK (quantidade > 0)
            );
        """)

    def adicionar_lote(self, especie, canteiro, estagio, data_plantio, quantidade, preco):
        with self.con:
            cur = self.con.execute(
                "INSERT INTO lotes (especie, canteiro, estagio, data_plantio, quantidade, preco) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (especie, canteiro, estagio, data_plantio, quantidade, preco))
        return cur.lastrowid

    def atualizar_lote(self, lote_id, especie, canteiro, estagio, data_plantio, preco):
        # A quantidade só muda por movimentação, para manter o histórico correto.
        with self.con:
            self.con.execute(
                "UPDATE lotes SET especie=?, canteiro=?, estagio=?, data_plantio=?, preco=? "
                "WHERE id=?",
                (especie, canteiro, estagio, data_plantio, preco, lote_id))

    def excluir_lote(self, lote_id):
        with self.con:
            self.con.execute("DELETE FROM lotes WHERE id=?", (lote_id,))

    def movimentar(self, lote_id, tipo, quantidade):
        if tipo not in TIPOS_MOVIMENTO:
            raise ValueError("Tipo de movimentação inválido.")
        if quantidade <= 0:
            raise ValueError("A quantidade deve ser maior que zero.")
        delta = quantidade if tipo == "Entrada" else -quantidade
        with self.con:
            cur = self.con.execute(
                "UPDATE lotes SET quantidade = quantidade + ? WHERE id=? AND quantidade + ? >= 0",
                (delta, lote_id, delta))
            if cur.rowcount == 0:
                raise ValueError("Estoque insuficiente ou lote inexistente.")
            self.con.execute(
                "INSERT INTO movimentos (lote_id, data, tipo, quantidade) VALUES (?, ?, ?, ?)",
                (lote_id, date.today().isoformat(), tipo, quantidade))

    def listar_lotes(self, busca=""):
        termo = f"%{busca}%"
        return self.con.execute(
            "SELECT * FROM lotes WHERE especie LIKE ? OR canteiro LIKE ? OR estagio LIKE ? "
            "ORDER BY especie, id", (termo, termo, termo)).fetchall()

    def historico(self, lote_id):
        return self.con.execute(
            "SELECT * FROM movimentos WHERE lote_id=? ORDER BY id DESC", (lote_id,)).fetchall()


# ---------------------------------------------------------------- Interface
def br_para_iso(texto):
    return datetime.strptime(texto.strip(), "%d/%m/%Y").date().isoformat()


def iso_para_br(texto):
    return date.fromisoformat(texto).strftime("%d/%m/%Y")


def opcoes(valores):
    return [ft.DropdownOption(key=v, text=v) for v in valores]


def main(page: ft.Page):
    page.title = "Viveiro de Mudas"
    page.theme = ft.Theme(color_scheme_seed=ft.Colors.GREEN)
    banco = Banco()
    resumo = ft.Text()
    lista = ft.ListView(expand=True)

    def avisar(titulo, texto):
        page.show_dialog(ft.AlertDialog(
            title=ft.Text(titulo), content=ft.Text(texto),
            actions=[ft.TextButton("OK", on_click=lambda e: page.pop_dialog())]))

    def atualizar():
        lotes = banco.listar_lotes(busca.value or "")
        lista.controls = [
            ft.ListTile(
                title=ft.Text(f"{l['especie']} ({l['quantidade']} mudas)"),
                subtitle=ft.Text(f"{l['estagio']} · Canteiro {l['canteiro'] or '-'} · "
                                 f"R$ {l['preco']:.2f}".replace(".", ",")),
                on_click=lambda e, lote=l: abrir_lote(lote))
            for l in lotes]
        resumo.value = f"{len(lotes)} lote(s) · {sum(l['quantidade'] for l in lotes)} mudas"
        page.update()

    def formulario(lote=None):
        novo = lote is None
        especie = ft.TextField(label="Espécie", value="" if novo else lote["especie"])
        canteiro = ft.TextField(label="Canteiro", value="" if novo else lote["canteiro"])
        estagio = ft.Dropdown(label="Estágio", options=opcoes(ESTAGIOS),
                              value=ESTAGIOS[0] if novo else lote["estagio"])
        plantio = ft.TextField(
            label="Plantio (dd/mm/aaaa)",
            value=date.today().strftime("%d/%m/%Y") if novo else iso_para_br(lote["data_plantio"]))
        quantidade = ft.TextField(label="Quantidade inicial",
                                  keyboard_type=ft.KeyboardType.NUMBER, visible=novo)
        preco = ft.TextField(
            label="Preço unitário (R$)", keyboard_type=ft.KeyboardType.NUMBER,
            value="" if novo else f"{lote['preco']:.2f}".replace(".", ","))
        erro = ft.Text(color=ft.Colors.RED)

        def salvar(e):
            try:
                nome = (especie.value or "").strip()
                if not nome:
                    raise ValueError("Informe a espécie.")
                try:
                    data = br_para_iso(plantio.value or "")
                except ValueError:
                    raise ValueError("Data inválida. Use dd/mm/aaaa.")
                try:
                    valor = float((preco.value or "").strip().replace(",", "."))
                except ValueError:
                    raise ValueError("Preço inválido.")
                if not 0 <= valor < float("inf"):
                    raise ValueError("Preço inválido.")
                local = (canteiro.value or "").strip()
                if novo:
                    qtd = (quantidade.value or "").strip()
                    if not qtd.isdecimal():
                        raise ValueError("Quantidade deve ser um número inteiro.")
                    banco.adicionar_lote(nome, local, estagio.value, data, int(qtd), valor)
                else:
                    banco.atualizar_lote(lote["id"], nome, local, estagio.value, data, valor)
            except ValueError as ex:
                erro.value = str(ex)
                page.update()
                return
            page.pop_dialog()
            atualizar()

        page.show_dialog(ft.AlertDialog(
            title=ft.Text("Novo lote" if novo else "Editar lote"),
            content=ft.Column([especie, canteiro, estagio, plantio, quantidade, preco, erro],
                              tight=True, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Cancelar", on_click=lambda e: page.pop_dialog()),
                     ft.Button("Salvar", on_click=salvar)]))

    def abrir_lote(lote):
        tipo = ft.Dropdown(label="Movimentação", options=opcoes(TIPOS_MOVIMENTO), value="Venda")
        qtd = ft.TextField(label="Quantidade", keyboard_type=ft.KeyboardType.NUMBER)
        erro = ft.Text(color=ft.Colors.RED)

        def registrar(e):
            texto = (qtd.value or "").strip()
            try:
                if not texto.isdecimal():
                    raise ValueError("Informe uma quantidade inteira.")
                banco.movimentar(lote["id"], tipo.value, int(texto))
            except ValueError as ex:
                erro.value = str(ex)
                page.update()
                return
            page.pop_dialog()
            atualizar()

        def editar(e):
            page.pop_dialog()
            formulario(lote)

        def historico(e):
            page.pop_dialog()
            linhas = [f"{iso_para_br(m['data'])}  {m['tipo']}: {m['quantidade']}"
                      for m in banco.historico(lote["id"])[:15]]
            avisar("Histórico", "\n".join(linhas) or "Sem movimentações.")

        def excluir(e):
            page.pop_dialog()

            def confirmar(e):
                banco.excluir_lote(lote["id"])
                page.pop_dialog()
                atualizar()

            page.show_dialog(ft.AlertDialog(
                modal=True, title=ft.Text("Excluir lote?"),
                content=ft.Text("O histórico também será apagado."),
                actions=[ft.TextButton("Cancelar", on_click=lambda e: page.pop_dialog()),
                         ft.TextButton("Excluir", on_click=confirmar)]))

        page.show_dialog(ft.AlertDialog(
            title=ft.Text(lote["especie"]),
            content=ft.Column([
                ft.Text(f"Em estoque: {lote['quantidade']}"), tipo, qtd, erro,
                ft.Button("Registrar", on_click=registrar),
                ft.Row([ft.TextButton("Editar", on_click=editar),
                        ft.TextButton("Histórico", on_click=historico),
                        ft.TextButton("Excluir", on_click=excluir)], wrap=True),
            ], tight=True, scroll=ft.ScrollMode.AUTO),
            actions=[ft.TextButton("Fechar", on_click=lambda e: page.pop_dialog())]))

    busca = ft.TextField(label="Buscar espécie, canteiro ou estágio",
                         on_change=lambda e: atualizar())
    page.appbar = ft.AppBar(title=ft.Text("Viveiro de Mudas"))
    page.floating_action_button = ft.FloatingActionButton(
        icon=ft.Icons.ADD, on_click=lambda e: formulario())
    page.add(ft.SafeArea(expand=True, content=ft.Column([busca, resumo, lista], expand=True)))
    atualizar()


if __name__ == "__main__":
    ft.run(main)
