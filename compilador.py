"""Fases de un mini compilador para un subconjunto de C (sin dependencias externas)."""
import re
from dataclasses import dataclass, field


class ErrorCompilacion(Exception):
    def __init__(self, fase, msg, linea=None):
        super().__init__(f"Error {fase}" + (f" (línea {linea})" if linea else "") + f": {msg}")
        self.linea = linea


# ───────────────────────── 1. Análisis léxico ─────────────────────────
TIPOS = {"int", "float", "bool", "string"}
RESERVADAS = TIPOS | {"if", "else", "while", "do", "for", "print", "return", "true", "false"}
PATRONES = [
    ("COMENTARIO", r"//[^\n]*|/\*[\s\S]*?\*/"),
    ("ESPACIO", r"\s+"),
    ("MALFORMADO", r"\d+(?:\.\d+)?[A-Za-z_]\w*"),
    ("DECIMAL", r"\d+\.\d+"),
    ("ENTERO", r"\d+"),
    ("CADENA", r'"(?:\\.|[^"\\\n])*"'),
    ("ID", r"[A-Za-z_]\w*"),
    ("OPERADOR", r"\+\+|--|\+=|-=|\*=|/(?!\*)=|==|!=|<=|>=|&&|\|\||[+\-*%<>=!]|/(?!\*)"),
    ("DELIMITADOR", r"[(){};,]"),
    ("DESCONOCIDO", r"."),
]
REGEX = re.compile("|".join(f"(?P<{n}>{p})" for n, p in PATRONES))


@dataclass
class Token:
    tipo: str
    lexema: str
    linea: int
    columna: int


def analizar_lexico(fuente):
    tokens, linea, inicio = [], 1, 0
    for m in REGEX.finditer(fuente):
        tipo, lex = m.lastgroup, m.group()
        col = m.start() - inicio + 1
        if tipo in ("MALFORMADO", "DESCONOCIDO"):
            raise ErrorCompilacion("léxico", f"símbolo no válido '{lex}'", linea)
        if tipo not in ("ESPACIO", "COMENTARIO"):
            if tipo == "ID" and lex in RESERVADAS:
                tipo = "RESERVADA"
            tokens.append(Token(tipo, lex, linea, col))
        if "\n" in lex:
            linea += lex.count("\n")
            inicio = m.start() + lex.rfind("\n") + 1
    tokens.append(Token("EOF", "fin de archivo", linea, 1))
    return tokens


# ───────────────────────── 2. Análisis sintáctico ─────────────────────
@dataclass
class Nodo:
    clase: str
    valor: object = None
    hijos: list = field(default_factory=list)
    linea: int = 0
    tipo: str = ""      # lo llena el semántico
    ref: str = ""       # nombre único de la variable


class Parser:
    PRECEDENCIA = [["||"], ["&&"], ["==", "!="], ["<", "<=", ">", ">="], ["+", "-"], ["*", "/", "%"]]

    def __init__(self, tokens):
        self.t, self.i = tokens, 0

    @property
    def actual(self):
        return self.t[self.i]

    def es(self, *lexemas):
        return self.actual.tipo != "CADENA" and self.actual.lexema in lexemas

    def avanzar(self):
        tok = self.actual
        self.i += 1
        return tok

    def error(self, msg):
        linea = self.actual.linea
        if "';'" in msg and self.i:
            linea = self.t[self.i - 1].linea
        raise ErrorCompilacion("sintáctico", f"{msg}; se encontró '{self.actual.lexema}'", linea)

    def esperar(self, lexema):
        if not self.es(lexema):
            self.error(f"se esperaba '{lexema}'")
        return self.avanzar()

    def identificador(self):
        if self.actual.tipo != "ID":
            self.error("se esperaba un identificador")
        return self.avanzar()

    def programa(self):
        sig = [x.lexema for x in self.t[self.i:self.i + 4]]
        if sig == ["int", "main", "(", ")"]:
            self.i += 4
            hijos = [self.bloque()]
            if self.actual.tipo != "EOF":
                self.error("no se permite código después de main")
        else:
            hijos = []
            while self.actual.tipo != "EOF":
                hijos.append(self.sentencia())
        return Nodo("Programa", hijos=hijos, linea=1)

    def bloque(self):
        ln = self.esperar("{").linea
        hijos = []
        while not self.es("}"):
            if self.actual.tipo == "EOF":
                self.error("falta '}'")
            hijos.append(self.sentencia())
        self.avanzar()
        return Nodo("Bloque", hijos=hijos, linea=ln)

    def condicion(self):
        self.esperar("(")
        e = self.expresion()
        self.esperar(")")
        return e

    def sentencia(self):
        ln = self.actual.linea
        if self.es("{"):
            return self.bloque()
        if self.es(";"):
            self.avanzar()
            return Nodo("Vacia", linea=ln)
        if self.es("if"):
            self.avanzar()
            hijos = [self.condicion(), self.sentencia()]
            if self.es("else"):
                self.avanzar()
                hijos.append(self.sentencia())
            return Nodo("If", hijos=hijos, linea=ln)
        if self.es("while"):
            self.avanzar()
            return Nodo("While", hijos=[self.condicion(), self.sentencia()], linea=ln)
        if self.es("do"):
            self.avanzar()
            cuerpo = self.sentencia()
            self.esperar("while")
            cond = self.condicion()
            self.esperar(";")
            return Nodo("DoWhile", hijos=[cuerpo, cond], linea=ln)
        if self.es("for"):
            self.avanzar()
            self.esperar("(")
            ini = self.declaracion() if self.es(*TIPOS) else self.asignacion()
            self.esperar(";")
            cond = self.expresion()
            self.esperar(";")
            paso = self.asignacion()
            self.esperar(")")
            return Nodo("For", hijos=[ini, cond, paso, self.sentencia()], linea=ln)
        if self.es("print"):
            self.avanzar()
            e = self.condicion()
            self.esperar(";")
            return Nodo("Print", hijos=[e], linea=ln)
        if self.es("return"):
            self.avanzar()
            hijos = [] if self.es(";") else [self.expresion()]
            self.esperar(";")
            return Nodo("Return", hijos=hijos, linea=ln)
        n = self.declaracion() if self.es(*TIPOS) else self.asignacion()
        self.esperar(";")
        return n

    def declaracion(self):
        tipo = self.avanzar()
        decls = []
        while True:
            nombre = self.identificador()
            hijos = []
            if self.es("="):
                self.avanzar()
                hijos = [self.expresion()]
            decls.append(Nodo("Declaracion", nombre.lexema, hijos, nombre.linea, tipo.lexema))
            if not self.es(","):
                break
            self.avanzar()
        return decls[0] if len(decls) == 1 else Nodo("Declaraciones", tipo.lexema, decls, tipo.linea)

    def asignacion(self):
        nombre = self.identificador()
        ln = nombre.linea
        var = Nodo("Variable", nombre.lexema, linea=ln)
        if self.es("++", "--"):
            op = self.avanzar().lexema[0]
            expr = Nodo("Binaria", op, [var, Nodo("Literal", 1, linea=ln, tipo="int")], ln)
        elif self.es("=", "+=", "-=", "*=", "/="):
            op = self.avanzar().lexema
            expr = self.expresion()
            if op != "=":
                expr = Nodo("Binaria", op[0], [var, expr], ln)
        else:
            self.error("se esperaba una asignación")
        return Nodo("Asignacion", nombre.lexema, [expr], ln)

    def expresion(self, nivel=0):
        if nivel == len(self.PRECEDENCIA):
            return self.unaria()
        izq = self.expresion(nivel + 1)
        while self.es(*self.PRECEDENCIA[nivel]):
            op = self.avanzar()
            izq = Nodo("Binaria", op.lexema, [izq, self.expresion(nivel + 1)], op.linea)
        return izq

    def unaria(self):
        if self.es("-", "!"):
            op = self.avanzar()
            return Nodo("Unaria", op.lexema, [self.unaria()], op.linea)
        tok = self.actual
        if self.es("("):
            return self.condicion()
        if tok.tipo == "ENTERO":
            val, tipo = int(tok.lexema), "int"
        elif tok.tipo == "DECIMAL":
            val, tipo = float(tok.lexema), "float"
        elif tok.tipo == "CADENA":
            val, tipo = re.sub(r"\\(.)", lambda m: {"n": "\n", "t": "\t"}.get(m[1], m[1]), tok.lexema[1:-1]), "string"
        elif self.es("true", "false"):
            val, tipo = tok.lexema == "true", "bool"
        elif tok.tipo == "ID":
            self.avanzar()
            return Nodo("Variable", tok.lexema, linea=tok.linea)
        else:
            self.error("se esperaba una expresión")
        self.avanzar()
        return Nodo("Literal", val, linea=tok.linea, tipo=tipo)


def rama(n):
    """Convierte un nodo del AST en (etiqueta, hijos) para dibujarlo."""
    c, h = n.clase, n.hijos
    hoja = lambda x: (x, [])
    parte = lambda nombre, x: (nombre, [rama(x)])
    if c == "Literal":
        if isinstance(n.valor, str):
            return hoja('"' + n.valor.replace("\n", "\\n").replace("\t", "\\t") + '"')
        return hoja(texto(n.valor))
    if c == "Variable":
        return hoja(n.valor)
    if c == "Declaracion":
        if h:
            return "=", [hoja(f"{n.tipo} {n.valor}"), rama(h[0])]
        return hoja(f"{n.tipo} {n.valor}")
    if c == "Asignacion":
        return "=", [hoja(n.valor), rama(h[0])]
    if c in ("Binaria", "Unaria"):
        return n.valor, [rama(x) for x in h]
    if c == "If":
        nombres = ["condición", "entonces", "si no"]
        return "if", [parte(t, x) for t, x in zip(nombres, h)]
    if c == "While":
        return "while", [parte("condición", h[0]), parte("hacer", h[1])]
    if c == "DoWhile":
        return "do-while", [parte("hacer", h[0]), parte("condición", h[1])]
    if c == "For":
        nombres = ["inicio", "condición", "paso", "cuerpo"]
        return "for", [parte(t, x) for t, x in zip(nombres, h)]
    etiqueta = {"Programa": "programa", "Bloque": "bloque", "Declaraciones": "declaraciones",
                "Print": "print", "Return": "return", "Vacia": ";"}[c]
    return etiqueta, [rama(x) for x in h]


def formato_arbol(raiz):
    """Árbol en texto plano, con líneas que salen de cada nodo."""
    etiqueta, hijos = rama(raiz)
    lineas = [etiqueta]

    def dibujar(hijos, prefijo):
        for i, (etiqueta, nietos) in enumerate(hijos):
            ultimo = i == len(hijos) - 1
            lineas.append(prefijo + ("└── " if ultimo else "├── ") + etiqueta)
            dibujar(nietos, prefijo + ("    " if ultimo else "│   "))

    dibujar(hijos, "")
    return "\n".join(lineas)


# ───────────────────────── 3. Análisis semántico ──────────────────────
@dataclass
class Simbolo:
    nombre: str
    tipo: str
    ambito: str
    linea: int
    ref: str
    valor: object = None


NUMERICOS = {"int", "float"}


class Semantico:
    def __init__(self):
        self.simbolos, self.errores, self.avisos = [], [], []
        self.ambitos = [("global", {})]
        self.bloques, self.cuenta = 0, {}

    def error(self, n, msg):
        self.errores.append(ErrorCompilacion("semántico", msg, n.linea))

    def buscar(self, n):
        for _, tabla in reversed(self.ambitos):
            if n.valor in tabla:
                return tabla[n.valor]
        self.error(n, f"'{n.valor}' no ha sido declarada")

    def compatible(self, destino, origen, n):
        if "?" in (destino, origen) or destino == origen:
            return
        if destino in NUMERICOS and origen in NUMERICOS:
            if destino == "int":
                self.avisos.append(f"Aviso (línea {n.linea}): se truncará float a int")
            return
        self.error(n, f"no se puede asignar {origen} a {destino}")

    def con_ambito(self, nodos):
        self.bloques += 1
        self.ambitos.append((f"bloque {self.bloques}", {}))
        for h in nodos:
            self.visitar(h)
        self.ambitos.pop()

    def visitar(self, n):
        c = n.clase
        if c in ("Bloque", "For"):
            self.con_ambito(n.hijos)
            if c == "For":
                self.condicion(n.hijos[1])
        elif c == "Declaracion":
            if n.hijos:
                self.visitar(n.hijos[0])
                self.compatible(n.tipo, n.hijos[0].tipo, n)
            ambito, tabla = self.ambitos[-1]
            if n.valor in tabla:
                self.error(n, f"'{n.valor}' ya fue declarada en este ámbito")
            else:
                k = self.cuenta.get(n.valor, 0)
                self.cuenta[n.valor] = k + 1
                # '#' no puede aparecer en un identificador: evita choques de nombres
                s = Simbolo(n.valor, n.tipo, ambito, n.linea, f"{n.valor}#{k}" if k else n.valor)
                tabla[n.valor] = s
                self.simbolos.append(s)
            n.ref = tabla[n.valor].ref
        else:
            for h in n.hijos:
                self.visitar(h)
            if c == "Literal":
                return
            if c == "Variable":
                s = self.buscar(n)
                n.tipo, n.ref = (s.tipo, s.ref) if s else ("?", n.valor)
            elif c == "Asignacion":
                s = self.buscar(n)
                if s:
                    n.tipo, n.ref = s.tipo, s.ref
                    self.compatible(s.tipo, n.hijos[0].tipo, n)
            elif c in ("Unaria", "Binaria"):
                n.tipo = self.tipo_operacion(n)
            elif c in ("If", "While"):
                self.condicion(n.hijos[0])
            elif c == "DoWhile":
                self.condicion(n.hijos[1])

    def condicion(self, e):
        if e.tipo not in ("bool", "int", "?"):
            self.error(e, f"la condición debe ser bool o int, no {e.tipo}")

    def tipo_operacion(self, n):
        t = [h.tipo for h in n.hijos]
        op = n.valor
        if "?" in t:
            return "?"
        num = all(x in NUMERICOS for x in t)
        if len(t) == 1:
            if op == "-" and num:
                return t[0]
            if op == "!" and t[0] in ("bool", "int"):
                return "bool"
        elif op in ("&&", "||"):
            if all(x in ("bool", "int") for x in t):
                return "bool"
        elif op in ("==", "!="):
            if num or t[0] == t[1]:
                return "bool"
        elif op in ("<", "<=", ">", ">="):
            if num:
                return "bool"
        elif op == "%":
            if t == ["int", "int"]:
                return "int"
        elif num:
            return "float" if "float" in t else "int"
        elif op == "+" and t == ["string", "string"]:
            return "string"
        self.error(n, f"operador '{op}' no válido para {' y '.join(t)}")
        return "?"


# ───────────────────────── 4. Código intermedio ───────────────────────
class Var(str):
    """Variable o temporal (para distinguirlos de las cadenas constantes)."""


class Temp(Var):
    """Temporal creado por el compilador."""


DEFECTO = {"int": 0, "float": 0.0, "bool": False, "string": ""}


def texto(x):
    if x is None:
        return ""
    if isinstance(x, Var):
        return str(x)
    if isinstance(x, bool):
        return "true" if x else "false"
    return repr(x)


class Generador:
    def __init__(self, usados=(), marcar_lineas=False):
        self.cod, self.nt, self.nl = [], 0, 0
        self.usados = set(usados)          # nombres del programa: no se reutilizan
        self.marcar_lineas = marcar_lineas  # solo para la ejecución paso a paso

    def linea(self, n):
        if self.marcar_lineas:
            self.emitir("linea", r=n)

    def emitir(self, op, a=None, b=None, r=None):
        self.cod.append((op, a, b, r))

    def temp(self):
        self.nt += 1
        while f"T{self.nt}" in self.usados:
            self.nt += 1
        return Temp(f"T{self.nt}")

    def etiqueta(self):
        self.nl += 1
        return f"L{self.nl}"

    def convertir(self, v, origen, destino):
        pares = {("int", "float"): "itof", ("float", "int"): "ftoi"}
        if (origen, destino) not in pares:
            return v
        t = self.temp()
        self.emitir(pares[origen, destino], v, r=t)
        return t

    def generar(self, raiz):
        self.fin = "FIN"  # solo se usa si hay un return
        self.sentencia(raiz)
        if any(q[0] == "goto" and q[3] == self.fin for q in self.cod):
            self.emitir("label", r=self.fin)
        return self.cod

    def sentencia(self, n):
        c, h = n.clase, n.hijos
        if c in ("Declaracion", "Asignacion", "Print", "Return", "If"):
            self.linea(n.linea)
        if c in ("Programa", "Bloque", "Declaraciones"):
            for x in h:
                self.sentencia(x)
        elif c in ("Declaracion", "Asignacion"):
            v = self.convertir(self.expr(h[0]), h[0].tipo, n.tipo) if h else DEFECTO[n.tipo]
            self.emitir("=", v, r=Var(n.ref))
        elif c == "Print":
            self.emitir("print", self.expr(h[0]))
        elif c == "Return":
            if h:
                self.expr(h[0])
            self.emitir("goto", r=self.fin)
        elif c == "If":
            sino, fin = self.etiqueta(), self.etiqueta()
            self.emitir("iffalse", self.expr(h[0]), r=sino)
            self.sentencia(h[1])
            self.emitir("goto", r=fin)
            self.emitir("label", r=sino)
            if len(h) == 3:
                self.sentencia(h[2])
            self.emitir("label", r=fin)
        elif c == "While":
            self.ciclo(h[0], [h[1]])
        elif c == "For":
            self.sentencia(h[0])
            self.ciclo(h[1], [h[3], h[2]])
        elif c == "DoWhile":
            ini = self.etiqueta()
            self.emitir("label", r=ini)
            self.sentencia(h[0])
            self.linea(h[1].linea)
            self.emitir("iftrue", self.expr(h[1]), r=ini)

    def ciclo(self, cond, cuerpo):
        ini, fin = self.etiqueta(), self.etiqueta()
        self.emitir("label", r=ini)
        self.linea(cond.linea)
        self.emitir("iffalse", self.expr(cond), r=fin)
        for x in cuerpo:
            self.sentencia(x)
        self.emitir("goto", r=ini)
        self.emitir("label", r=fin)

    def expr(self, n):
        if n.clase == "Literal":
            return n.valor
        if n.clase == "Variable":
            return Var(n.ref)
        if n.clase == "Unaria":
            v, t = self.expr(n.hijos[0]), self.temp()
            self.emitir("neg" if n.valor == "-" else "!", v, r=t)
            return t
        izq, der = n.hijos
        if n.valor in ("&&", "||"):  # evaluación en cortocircuito
            t, fin = self.temp(), self.etiqueta()
            self.emitir("!", self.expr(izq), r=t)
            self.emitir("!", t, r=t)
            self.emitir("iffalse" if n.valor == "&&" else "iftrue", t, r=fin)
            self.emitir("!", self.expr(der), r=t)
            self.emitir("!", t, r=t)
            self.emitir("label", r=fin)
            return t
        a, b = self.expr(izq), self.expr(der)
        if {izq.tipo, der.tipo} == NUMERICOS:
            a = self.convertir(a, izq.tipo, "float")
            b = self.convertir(b, der.tipo, "float")
        t = self.temp()
        self.emitir(n.valor, a, b, t)
        return t


def formato_tac(cod):
    salida = []
    for op, a, b, r in cod:
        if op == "label":
            salida.append(f"{r}:")
            continue
        if op == "goto":
            s = f"goto {r}"
        elif op in ("iffalse", "iftrue"):
            s = f"{'ifFalse' if op == 'iffalse' else 'if'} {texto(a)} goto {r}"
        elif op == "print":
            s = f"print {texto(a)}"
        elif op == "=":
            s = f"{r} = {texto(a)}"
        elif b is None:
            s = f"{r} = {op} {texto(a)}"
        else:
            s = f"{r} = {texto(a)} {op} {texto(b)}"
        salida.append("    " + s)
    return "\n".join(salida)


# ───────────────────────── 5. Optimización ────────────────────────────
def dividir(a, b):
    if b == 0:
        raise ErrorCompilacion("de ejecución", "división entre cero")
    if isinstance(a, float) or isinstance(b, float):
        return a / b
    q = abs(a) // abs(b)
    return q if (a < 0) == (b < 0) else -q


OPERACIONES = {
    "+": lambda a, b: a + b, "-": lambda a, b: a - b, "*": lambda a, b: a * b,
    "/": dividir, "%": lambda a, b: a - b * dividir(a, b),
    "==": lambda a, b: a == b, "!=": lambda a, b: a != b,
    "<": lambda a, b: a < b, "<=": lambda a, b: a <= b,
    ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
    "neg": lambda a: -a, "!": lambda a: not a, "itof": float, "ftoi": int,
}
SALTOS = ("goto", "iffalse", "iftrue")


def plegar(cod, notas):
    """Propagación y plegado de constantes + simplificación algebraica, por bloque básico."""
    conocidos, salida = {}, []
    for op, a, b, r in cod:
        if op == "label":
            conocidos = {}
            salida.append((op, a, b, r))
            continue
        na = conocidos.get(a, a) if isinstance(a, Var) else a
        nb = conocidos.get(b, b) if isinstance(b, Var) else b
        if (texto(na), texto(nb)) != (texto(a), texto(b)):
            notas.add("Propagación de constantes y copias")
        a, b = na, nb
        constante = lambda x: x is not None and not isinstance(x, Var)
        if op in OPERACIONES and constante(a) and (b is None or constante(b)):
            try:
                a = OPERACIONES[op](a) if b is None else OPERACIONES[op](a, b)
                op, b = "=", None
                notas.add("Plegado de constantes")
            except (ErrorCompilacion, OverflowError, ValueError):
                pass  # se deja para que falle en ejecución
        elif b is not None:
            es = lambda x, v: not isinstance(x, (Var, str, bool)) and x == v
            nuevo = None
            if (op in "+-" and es(b, 0)) or (op in "*/" and es(b, 1)):
                nuevo = a
            elif (op == "+" and es(a, 0)) or (op == "*" and es(a, 1)):
                nuevo = b
            elif op == "*" and any(type(x) is int and x == 0 for x in (a, b)):
                nuevo = 0
            if nuevo is not None:
                op, a, b = "=", nuevo, None
                notas.add("Simplificación algebraica")
        if op in ("iffalse", "iftrue") and not isinstance(a, Var):
            notas.add("Eliminación de saltos con condición constante")
            if bool(a) != (op == "iftrue"):
                continue
            op, a = "goto", None
        if isinstance(r, Var):
            conocidos = {k: v for k, v in conocidos.items()
                         if k != r and not (isinstance(v, Var) and v == r)}
            if op == "=" and not (isinstance(a, Var) and a == r):
                conocidos[r] = a
        salida.append((op, a, b, r))
    return salida


def limpiar(cod, notas):
    """Código inalcanzable, saltos y etiquetas sobrantes, temporales sin uso."""
    salida, muerto = [], False
    for q in cod:
        if q[0] == "label":
            muerto = False
        if muerto:
            notas.add("Eliminación de código inalcanzable")
            continue
        salida.append(q)
        muerto = q[0] == "goto"
    salida = [q for i, q in enumerate(salida)
              if not (q[0] == "goto" and i + 1 < len(salida)
                      and salida[i + 1][0] == "label" and salida[i + 1][3] == q[3])]
    destinos = {q[3] for q in salida if q[0] in SALTOS}
    salida = [q for q in salida if q[0] != "label" or q[3] in destinos]
    usados = {x for q in salida for x in (q[1], q[2]) if isinstance(x, Var)}
    res = []
    for q in salida:
        r = q[3]
        puede_fallar = q[0] in ("/", "%", "ftoi")
        if isinstance(r, Temp) and r not in usados and not puede_fallar:
            notas.add("Eliminación de temporales sin uso")
            continue
        res.append(q)
    return res


def optimizar(cod):
    notas = set()
    while True:
        nuevo = limpiar(plegar(cod, notas), notas)
        if repr(nuevo) == repr(cod):
            return nuevo, sorted(notas)
        cod = nuevo


# ───────────────────────── 6. Código objeto ───────────────────────────
MNEMONICOS = {"+": "ADD", "-": "SUB", "*": "MUL", "/": "DIV", "%": "MOD", "==": "CEQ",
              "!=": "CNE", "<": "CLT", "<=": "CLE", ">": "CGT", ">=": "CGE",
              "neg": "NEG", "!": "NOT", "itof": "ITOF", "ftoi": "FTOI"}
INVERSOS = {v: k for k, v in MNEMONICOS.items()}


def generar_objeto(cod):
    obj = []

    def cargar(reg, x):
        obj.append(("LOAD" if isinstance(x, Var) else "MOVI", reg, x))

    for op, a, b, r in cod:
        if op == "label":
            obj.append(("LABEL", r, None))
        elif op == "goto":
            obj.append(("JMP", r, None))
        elif op == "linea":
            obj.append(("LINE", r, None))
        else:
            cargar("R1", a)
            if op in ("iffalse", "iftrue"):
                obj.append(("JZ" if op == "iffalse" else "JNZ", "R1", r))
            elif op == "print":
                obj.append(("OUT", "R1", None))
            else:
                if b is not None:
                    cargar("R2", b)
                    obj.append((MNEMONICOS[op], "R1", "R2"))
                elif op != "=":
                    obj.append((MNEMONICOS[op], "R1", None))
                obj.append(("STORE", "R1", r))
    obj.append(("HALT", None, None))
    return obj


def formato_objeto(obj):
    salida = []
    for op, x, y in obj:
        if op == "LABEL":
            salida.append(f"{x}:")
            continue
        args = [str(x)] if x is not None else []
        if y is not None:
            args.append(texto(y) if op in ("MOVI", "LOAD") else str(y))
        salida.append(f"    {op:<6}{', '.join(args)}")
    return "\n".join(salida)


# ───────────────────────── 7. Ejecución (máquina virtual) ─────────────
def ejecutar(obj, max_pasos=200_000):
    """Corre el programa completo y devuelve (salida, memoria, instrucciones)."""
    for estado in maquina(obj, max_pasos):
        pass
    return estado[1:]


def maquina(obj, max_pasos=200_000):
    """Genera (línea, salida, memoria, instrucciones); línea es None al terminar."""
    etiquetas = {x: i for i, (op, x, _) in enumerate(obj) if op == "LABEL"}
    reg, mem, salida = {}, {}, []
    pc = pasos = 0
    while True:
        op, x, y = obj[pc]
        pc += 1
        pasos += 1
        if pasos > max_pasos:
            raise ErrorCompilacion("de ejecución", "límite de pasos superado (¿ciclo infinito?)")
        if op == "HALT":
            yield None, salida, mem, pasos
            return
        if op == "LINE":
            yield x, salida, mem, pasos
        if op == "MOVI":
            reg[x] = y
        elif op == "LOAD":
            reg[x] = mem[y]
        elif op == "STORE":
            mem[y] = reg[x]
        elif op == "JMP":
            pc = etiquetas[x]
        elif op in ("JZ", "JNZ"):
            if bool(reg[x]) == (op == "JNZ"):
                pc = etiquetas[y]
        elif op == "OUT":
            v = reg[x]
            salida.append(v if isinstance(v, str) else texto(v))
            if len(salida) > 2000:
                raise ErrorCompilacion("de ejecución", "demasiada salida")
        elif op not in ("LABEL", "LINE"):
            args = [reg[x]] if y is None else [reg[x], reg[y]]
            try:
                reg[x] = OPERACIONES[INVERSOS[op]](*args)
            except (OverflowError, ValueError):
                raise ErrorCompilacion("de ejecución", "número fuera de rango")


# ───────────────────────── Tubería completa ───────────────────────────
def compilar(fuente):
    """Ejecuta las fases 1-6 y devuelve lo que se haya logrado antes del primer fallo."""
    res = {"errores": [], "avisos": [], "fase_fallida": None}
    fase = "lexico"
    try:
        res["tokens"] = analizar_lexico(fuente)
        fase = "sintactico"
        res["ast"] = Parser(res["tokens"]).programa()
        fase = "semantico"
        sem = Semantico()
        sem.visitar(res["ast"])
        res["simbolos"], res["avisos"] = sem.simbolos, sem.avisos
        if sem.errores:
            res["errores"], res["fase_fallida"] = sem.errores, fase
            return res
        fase = "intermedio"
        res["tac"] = Generador(s.nombre for s in sem.simbolos).generar(res["ast"])
        fase = "optimizacion"
        res["opt"], res["notas"] = optimizar(res["tac"])
        fase = "objeto"
        res["objeto"] = generar_objeto(res["opt"])
    except ErrorCompilacion as e:
        res["errores"], res["fase_fallida"] = [e], fase
    except RecursionError:
        res["errores"] = [ErrorCompilacion("interno", "el código está demasiado anidado")]
        res["fase_fallida"] = fase
    return res
