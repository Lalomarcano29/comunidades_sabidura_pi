from django.db import migrations, models


def asegurar_indice_telefono(apps, schema_editor):
    Usuario = apps.get_model("usuarios", "Usuario")
    coleccion = schema_editor.connection.database[Usuario._meta.db_table]
    duplicados = coleccion.aggregate([
        {"$match": {"telefono": {"$gt": ""}}},
        {"$group": {"_id": "$telefono", "n": {"$sum": 1}}},
        {"$match": {"n": {"$gt": 1}}},
        {"$limit": 1},
    ])
    if next(duplicados, None) is not None:
        raise RuntimeError(
            "Hay teléfonos duplicados en usuarios. Corrige los registros en Atlas "
            "antes de volver a aplicar la migración 0008."
        )
    coleccion.create_index(
        [("telefono", 1)],
        name="uniq_usuario_telefono",
        unique=True,
        partialFilterExpression={"telefono": {"$gt": ""}},
    )


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("usuarios", "0007_usuario_privacidad_aceptada_en")]

    operations = [
        migrations.RunPython(asegurar_indice_telefono, migrations.RunPython.noop),
        migrations.AddField(
            model_name="usuario",
            name="comuna",
            field=models.CharField(blank=True, default="", max_length=100),
        ),
    ]
