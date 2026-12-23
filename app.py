"""Simulador visual de compilador. Ejecutar:  python app.py"""
import tkinter as tk
from tkinter import ttk, filedialog

from compilador import (compilar, maquina, generar_objeto, Generador, formato_tac,
                        formato_objeto, texto, ErrorCompilacion, Temp,
                        formato_arbol)

EJEMPLO = """int main() {
    int n = 5;
    int factorial = 1;
    float promedio = 0;

    for (int i = 1; i <= n; i++) {
        factorial = factorial * i;
        promedio += i;
    }
    promedio = promedio / n;

    int extra = 2 * 3 + 4;   // se optimiza
    if (factorial > 100 && extra == 10) {
        print("Factorial:");
        print(factorial);
    } else {
        print("Es pequeño");
    }
    print(promedio);
    return 0;
}
"""

FASES = [("lexico", "1. Léxico"), ("sintactico", "2. Sintáctico"), ("semantico", "3. Semántico"),
         ("intermedio", "4. Intermedio"), ("optimizacion", "5. Optimizar"),
         ("objeto", "6. Objeto"), ("ejecucion", "7. Ejecución")]
MONO = ("Consolas", 11)


def con_scroll(padre, widget_cls, **kw):
    marco = ttk.Frame(padre)
    w = widget_cls(marco, **kw)
    vert = ttk.Scrollbar(marco, orient="vertical", command=w.yview)
    horiz = ttk.Scrollbar(marco, orient="horizontal", command=w.xview)
    w.configure(yscrollcommand=vert.set, xscrollcommand=horiz.set)
    w.grid(row=0, column=0, sticky="nsew")
    vert.grid(row=0, column=1, sticky="ns")
    horiz.grid(row=1, column=0, sticky="ew")
    marco.rowconfigure(0, weight=1)
    marco.columnconfigure(0, weight=1)
    return marco, w


def caja(padre):
    return con_scroll(padre, tk.Text, font=MONO, wrap="none", state="disabled", width=30)


def tabla(padre, columnas):
    marco, t = con_scroll(padre, ttk.Treeview, columns=columnas, show="headings")
    for c in columnas:
        t.heading(c, text=c)
        t.column(c, width=95, anchor="center")
    return marco, t


def poner(w, contenido):
    w.configure(state="normal")
    w.delete("1.0", "end")
    w.insert("1.0", contenido)
    w.configure(state="disabled")


def llenar(t, filas):
    t.delete(*t.get_children())
    for f in filas:
        t.insert("", "end", values=f)


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Simulador de Compilador")
        self.geometry("1200x720")
        self.pendiente = None
        self.res = {}
        self.vm = self.auto = None
        ttk.Style().configure("Treeview", rowheight=24)

        barra = ttk.Frame(self, padding=6)
        barra.pack(fill="x")
        for nombre, cmd in [("▶ Ejecutar todo (F5)", self.correr), ("Abrir", self.abrir),
                            ("Guardar", self.guardar), ("Ejemplo", self.cargar_ejemplo)]:
            ttk.Button(barra, text=nombre, command=cmd).pack(side="left", padx=3)

        self.estado = tk.Label(self, anchor="w", padx=8, pady=4, font=("Segoe UI", 10, "bold"))
        self.estado.pack(side="bottom", fill="x")

        panel = ttk.PanedWindow(self, orient="horizontal")
        panel.pack(fill="both", expand=True, padx=6)

        izq = ttk.LabelFrame(panel, text="Código fuente")
        marco, self.editor = con_scroll(izq, tk.Text, font=MONO, wrap="none", undo=True, width=40)
        marco.pack(fill="both", expand=True)
        self.editor.tag_configure("error", background="#ffd5d5")
        self.editor.bind("<<Modified>>", self.modificado)
        panel.add(izq, weight=1)

        principal = ttk.Notebook(panel)
        panel.add(principal, weight=3)
        self.crear_fases(principal)

        self.bind("<F5>", lambda e: self.correr())
        self.bind("<F10>", lambda e: self.paso())
        self.editor.tag_configure("actual", background="#fff2a8")
        self.cargar_ejemplo()

    # ── interfaz ──
    def crear_fases(self, principal):
        pestana = ttk.Frame(principal)
        principal.add(pestana, text="Fases de compilación")
        self.sub = ttk.Notebook(pestana)
        self.sub.pack(fill="both", expand=True)
        marcos = {}
        for clave, nombre in FASES:
            marcos[clave] = ttk.Frame(self.sub)
            self.sub.add(marcos[clave], text=nombre)

        m, self.tokens = tabla(marcos["lexico"], ("Línea", "Columna", "Token", "Lexema"))
        m.pack(fill="both", expand=True)
        self.salidas = {}
        for clave in ("intermedio", "optimizacion", "objeto"):
            m, self.salidas[clave] = caja(marcos[clave])
            m.pack(fill="both", expand=True)

        # sintáctico: árbol en texto plano
        m, self.salidas["sintactico"] = caja(marcos["sintactico"])
        m.pack(fill="both", expand=True)

        # semántico: mensaje + tabla de símbolos
        self.salidas["semantico"] = self.mensaje(marcos["semantico"])
        m, self.simbolos = tabla(marcos["semantico"], ("Nombre", "Tipo", "Ámbito", "Línea"))
        m.pack(fill="both", expand=True)

        # ejecución paso a paso
        e = marcos["ejecucion"]
        botones = ttk.Frame(e, padding=4)
        botones.pack(fill="x")
        ttk.Button(botones, text="Siguiente paso (F10)", command=self.paso).pack(side="left", padx=2)
        self.boton_auto = ttk.Button(botones, text="Automático", command=self.alternar_auto)
        self.boton_auto.pack(side="left", padx=2)
        ttk.Button(botones, text="Reiniciar", command=self.reiniciar).pack(side="left", padx=2)
        self.info = ttk.Label(e, padding=4)
        self.info.pack(fill="x")
        v = ttk.LabelFrame(e, text="Variables")
        v.pack(fill="both", expand=True)
        m, self.variables = tabla(v, ("Variable", "Valor"))
        m.pack(fill="both", expand=True)
        c = ttk.LabelFrame(e, text="Salida")
        c.pack(fill="both", expand=True)
        m, self.salidas["ejecucion"] = caja(c)
        m.pack(fill="both", expand=True)
        for w in (self.variables, self.salidas["ejecucion"]):
            w.configure(height=6)

    def mensaje(self, padre):
        w = tk.Text(padre, font=MONO, height=4, width=30, wrap="word", state="disabled")
        w.pack(fill="x")
        return w

    # ── archivos ──
    def poner_codigo(self, codigo):
        self.editor.delete("1.0", "end")
        self.editor.insert("1.0", codigo)

    def cargar_ejemplo(self):
        self.poner_codigo(EJEMPLO)

    def abrir(self):
        ruta = filedialog.askopenfilename(filetypes=[("Código", "*.c *.txt"), ("Todos", "*.*")])
        if ruta:
            try:
                with open(ruta, encoding="utf-8") as f:
                    self.poner_codigo(f.read())
            except (OSError, UnicodeDecodeError) as e:
                self.marcar_estado(f"No se pudo abrir: {e}", False)

    def guardar(self):
        ruta = filedialog.asksaveasfilename(defaultextension=".c")
        if ruta:
            try:
                with open(ruta, "w", encoding="utf-8") as f:
                    f.write(self.editor.get("1.0", "end-1c"))
            except OSError as e:
                self.marcar_estado(f"No se pudo guardar: {e}", False)

    # ── compilación ──
    def modificado(self, _=None):
        if not self.editor.edit_modified():
            return
        self.editor.edit_modified(False)
        if self.pendiente:
            self.after_cancel(self.pendiente)
        self.pendiente = self.after(400, self.analizar)

    def marcar_estado(self, msg, ok):
        self.estado.configure(text=msg, fg="#0a6b2b" if ok else "#b00020")

    def analizar(self):
        if self.pendiente:
            self.after_cancel(self.pendiente)
            self.pendiente = None
        r = self.res = compilar(self.editor.get("1.0", "end-1c"))
        errores, fallo = r["errores"], r["fase_fallida"]
        orden = [c for c, _ in FASES]

        llenar(self.tokens, [(t.linea, t.columna, t.tipo, t.lexema) for t in r.get("tokens", [])[:-1]])
        textos = {c: "" for c in orden[1:]}
        if "ast" in r:
            textos["sintactico"] = ("✔ Sintaxis correcta. Árbol de sintaxis abstracta:\n\n"
                                    + formato_arbol(r["ast"]))
        if "simbolos" in r:
            resumen = [str(e) for e in errores] or ["✔ Tipos y declaraciones correctos."]
            textos["semantico"] = "\n".join(resumen + r["avisos"])
        if "tac" in r:
            textos["intermedio"] = formato_tac(r["tac"])
        if "opt" in r:
            notas = "\n".join(f"  • {n}" for n in r["notas"]) or "  (ninguna)"
            textos["optimizacion"] = (f"Instrucciones: {len(r['tac'])} → {len(r['opt'])}\n"
                                      f"Técnicas aplicadas:\n{notas}\n\n{formato_tac(r['opt'])}")
        if "objeto" in r:
            textos["objeto"] = formato_objeto(r["objeto"])
            textos["ejecucion"] = ""
        if fallo:
            for c in orden[orden.index(fallo):]:
                if c == fallo:
                    textos[c] = "\n".join(map(str, errores))
                else:
                    textos[c] = "No se llegó a esta fase."
        for c, w in self.salidas.items():
            poner(w, textos[c])

        for i, c in enumerate(orden):
            marca = ""
            if fallo == c:
                marca = " ✖"
            elif c != "ejecucion" and (not fallo or i < orden.index(fallo)):
                marca = " ✔"
            self.sub.tab(i, text=FASES[i][1] + marca)

        llenar(self.simbolos, [(x.nombre, x.tipo, x.ambito, x.linea) for x in r.get("simbolos", [])])
        self.detener()
        llenar(self.variables, [])
        self.info.configure(text="Presiona F10 para avanzar línea por línea.")

        self.editor.tag_remove("error", "1.0", "end")
        for e in errores:
            if e.linea:
                self.editor.tag_add("error", f"{e.linea}.0", f"{e.linea}.end")
        if errores:
            self.marcar_estado(str(errores[0]), False)
        else:
            self.marcar_estado(f"✔ Compilación correcta ({len(r['avisos'])} avisos)", True)

    # ── ejecución ──
    def detener(self):
        if self.auto:
            self.after_cancel(self.auto)
        self.auto = self.vm = None
        self.boton_auto.configure(text="Automático")
        self.editor.tag_remove("actual", "1.0", "end")

    def preparar(self):
        """Compila y deja la máquina virtual lista. Devuelve False si hay errores."""
        self.analizar()
        if self.res["errores"]:
            self.sub.select([c for c, _ in FASES].index(self.res["fase_fallida"]))
            return False
        # sin optimizar, para que se pueda recorrer cada línea del código
        nombres = [x.nombre for x in self.res["simbolos"]]
        tac = Generador(nombres, marcar_lineas=True).generar(self.res["ast"])
        self.vm = maquina(generar_objeto(tac))
        poner(self.salidas["ejecucion"], "")
        return True

    def reiniciar(self):
        if self.preparar():
            self.sub.select(6)

    def avanzar(self):
        """Ejecuta hasta la siguiente línea. Devuelve False al terminar o fallar."""
        try:
            linea, salida, memoria, pasos = next(self.vm)
        except ErrorCompilacion as e:
            self.info.configure(text=str(e))
            self.marcar_estado(str(e), False)
            self.sub.tab(6, text=FASES[6][1] + " ✖")
            self.detener()
            return False
        llenar(self.variables, [(k, texto(v)) for k, v in memoria.items() if not isinstance(k, Temp)])
        poner(self.salidas["ejecucion"], "\n".join(salida))
        self.salidas["ejecucion"].see("end")
        self.editor.tag_remove("actual", "1.0", "end")
        if linea is None:
            self.info.configure(text=f"✔ Fin del programa ({pasos} instrucciones).")
            self.sub.tab(6, text=FASES[6][1] + " ✔")
            self.detener()
            return False
        self.editor.tag_add("actual", f"{linea}.0", f"{linea + 1}.0")
        self.editor.see(f"{linea}.0")
        codigo = self.editor.get(f"{linea}.0", f"{linea}.end").strip()
        self.info.configure(text=f"Por ejecutar, línea {linea}:  {codigo}")
        return True

    def paso(self):
        if self.vm is None and not self.preparar():
            return
        self.sub.select(6)
        self.avanzar()

    def alternar_auto(self):
        if self.auto:
            self.after_cancel(self.auto)
            self.auto = None
            self.boton_auto.configure(text="Automático")
            return
        if self.vm is None and not self.preparar():
            return
        self.boton_auto.configure(text="Pausa")
        self.tic()

    def tic(self):
        if self.avanzar():
            self.auto = self.after(600, self.tic)

    def correr(self):
        if not self.preparar():
            return
        self.sub.select(6)
        while self.avanzar():
            pass


if __name__ == "__main__":
    App().mainloop()
