"""CP-19: concurrencia por el último cupo (HU-021, HU-025).

Prueba: qa.persona2 y qa.persona3 intentan inscribirse AL MISMO TIEMPO en una
actividad que tiene un solo cupo. Se repite en varias rondas, y en cada ronda
qa.persona1 publica una actividad nueva de 1 cupo.

Resultado esperado en cada ronda:
  - exactamente una inscripción 201 Created y un rechazo 409 Conflict
    ("No quedan cupos disponibles.");
  - la ficha queda con cupos disponibles = 0 (nunca negativo ni sobreinscrita).

Uso (con el backend corriendo y el entorno virtual activo):
    python docs/qa/scripts/cp19_ultimo_cupo.py
La contraseña de las cuentas QA se pide al ejecutar y no se muestra ni se guarda.
El script no imprime tokens.
"""

import getpass
import threading

import requests

BASE_URL = "http://127.0.0.1:8000"
RONDAS = 5
CORREOS = {
    "creadora": "qa.persona1@ejemplo.cl",
    "persona2": "qa.persona2@ejemplo.cl",
    "persona3": "qa.persona3@ejemplo.cl",
}
# Taxonomías cargadas en la base comunidades_qa: "Taller" (categoría) y "Bajo" (esfuerzo)
ID_CATEGORIA = "6b13235b40cc1fd11a28c0ff"
ID_ESFUERZO = "6b13235b40cc1fd11a28c101"


def iniciar_sesion(correo, clave):
    r = requests.post(f"{BASE_URL}/api/usuarios/login/",
                      json={"correo": correo, "password": clave}, timeout=30)
    if r.status_code != 200:
        raise SystemExit(f"No se pudo iniciar sesión con {correo}: {r.status_code} {r.json().get('detail', '')}")
    return {"Authorization": f"Bearer {r.json()['id_token']}"}


def publicar_actividad(cabecera, ronda):
    cuerpo = {
        "titulo": f"Último cupo QA - ronda {ronda}",
        "descripcion": "Actividad de prueba para CP-19 (un solo cupo).",
        "modalidad": "online",
        "clasificacion": {
            "categoria": {"taxonomia_id": ID_CATEGORIA},
            "nivel_esfuerzo": {"taxonomia_id": ID_ESFUERZO},
            "accesibilidad": [],
        },
        "horario": {"inicio": "2026-12-20T15:00:00-03:00", "fin": "2026-12-20T17:00:00-03:00"},
        "cupos": {"total": 1},
        "costo": {"monto": 0},
    }
    r = requests.post(f"{BASE_URL}/api/actividades/", json=cuerpo, headers=cabecera, timeout=30)
    if r.status_code != 201:
        raise SystemExit(f"No se pudo publicar la actividad de la ronda {ronda}: {r.status_code} {r.text[:200]}")
    return r.json()["id"]


def carrera(actividad_id, cabeceras):
    """Lanza las dos inscripciones a la vez y devuelve {persona: (código, texto)}."""
    salida = {}
    largada = threading.Barrier(len(cabeceras))

    def inscribir(nombre, cabecera):
        sesion = requests.Session()
        largada.wait()  # ambas parten exactamente juntas
        r = sesion.post(f"{BASE_URL}/api/actividades/{actividad_id}/inscribir/", headers=cabecera, timeout=30)
        datos = r.json()
        salida[nombre] = (r.status_code, datos.get("estado") or datos.get("detail", ""))

    hilos = [threading.Thread(target=inscribir, args=(n, c)) for n, c in cabeceras.items()]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()
    return salida


def main():
    clave = getpass.getpass("Contraseña de las cuentas QA (no se mostrará): ")
    creadora = iniciar_sesion(CORREOS["creadora"], clave)
    participantes = {n: iniciar_sesion(CORREOS[n], clave) for n in ("persona2", "persona3")}

    print(f"\nCP-19 · Concurrencia por el último cupo · {RONDAS} rondas\n")
    aprobadas = 0
    for ronda in range(1, RONDAS + 1):
        actividad_id = publicar_actividad(creadora, ronda)
        resultado = carrera(actividad_id, participantes)
        ficha = requests.get(f"{BASE_URL}/api/actividades/{actividad_id}/", headers=creadora, timeout=30).json()
        disponible = ficha["cupos"]["disponible"]

        codigos = sorted(c for c, _ in resultado.values())
        ok = codigos == [201, 409] and disponible == 0
        aprobadas += ok
        print(f"Ronda {ronda} · actividad {actividad_id}")
        for nombre, (codigo, texto) in sorted(resultado.items()):
            print(f"   {nombre}: {codigo} · {texto}")
        print(f"   cupos disponibles después: {disponible} · {'OK' if ok else 'FALLA'}\n")

    print(f"Resultado: {aprobadas} de {RONDAS} rondas correctas "
          f"({'Aprobado' if aprobadas == RONDAS else 'Fallido'})")


if __name__ == "__main__":
    main()
