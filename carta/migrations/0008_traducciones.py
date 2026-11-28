"""Pasa el inglés de la carta de columnas *_en a tablas de traducción (una fila por objeto e idioma).

Orden: crea las tablas, copia el inglés que exista y recién entonces borra las columnas.
Al revertir, el inglés vuelve a las columnas y las tablas se borran (con los otros idiomas que tengan).
"""

import carta.models
import django.db.models.deletion
from django.db import migrations, models

COPIAS = [
    # (modelo, tabla de traducción, FK en la traducción, {columna vieja: campo de la traducción})
    ("Categoria", "CategoriaTraduccion", "categoria", {"nombre_en": "nombre"}),
    ("Producto", "ProductoTraduccion", "producto", {"nombre_en": "nombre", "descripcion_en": "descripcion"}),
    ("GrupoOpcion", "GrupoOpcionTraduccion", "grupo", {"nombre_en": "nombre"}),
    ("OpcionProducto", "OpcionProductoTraduccion", "opcion", {"nombre_en": "nombre"}),
]


def columnas_a_filas(apps, schema_editor):
    for modelo, tabla, fk, campos in COPIAS:
        Modelo = apps.get_model("carta", modelo)
        Traduccion = apps.get_model("carta", tabla)
        filas = []
        for objeto in Modelo.objects.all():
            textos = {destino: getattr(objeto, origen).strip() for origen, destino in campos.items()}
            if any(textos.values()):
                filas.append(Traduccion(idioma="en", **{fk: objeto}, **textos))
        Traduccion.objects.bulk_create(filas)


def filas_a_columnas(apps, schema_editor):
    for modelo, tabla, fk, campos in COPIAS:
        Traduccion = apps.get_model("carta", tabla)
        for fila in Traduccion.objects.filter(idioma="en").select_related(fk):
            objeto = getattr(fila, fk)
            for origen, destino in campos.items():
                setattr(objeto, origen, getattr(fila, destino))
            objeto.save(update_fields=list(campos))


class Migration(migrations.Migration):

    dependencies = [
        ('carta', '0007_nombres_en_ingles'),
    ]

    operations = [
        migrations.CreateModel(
            name='CategoriaTraduccion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('idioma', models.CharField(choices=carta.models.idiomas_de_traduccion, max_length=10)),
                ('nombre', models.CharField(max_length=100)),
                ('categoria', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='traducciones', to='carta.categoria')),
            ],
            options={
                'verbose_name': 'traducción de la categoría',
                'verbose_name_plural': 'traducciones de la categoría',
                'ordering': ['idioma'],
                'abstract': False,
                'constraints': [models.UniqueConstraint(fields=('categoria', 'idioma'), name='carta_categoria_traduccion_unica')],
            },
        ),
        migrations.CreateModel(
            name='GrupoOpcionTraduccion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('idioma', models.CharField(choices=carta.models.idiomas_de_traduccion, max_length=10)),
                ('nombre', models.CharField(max_length=100)),
                ('grupo', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='traducciones', to='carta.grupoopcion')),
            ],
            options={
                'verbose_name': 'traducción del grupo de opciones',
                'verbose_name_plural': 'traducciones del grupo de opciones',
                'ordering': ['idioma'],
                'abstract': False,
                'constraints': [models.UniqueConstraint(fields=('grupo', 'idioma'), name='carta_grupo_traduccion_unica')],
            },
        ),
        migrations.CreateModel(
            name='OpcionProductoTraduccion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('idioma', models.CharField(choices=carta.models.idiomas_de_traduccion, max_length=10)),
                ('nombre', models.CharField(max_length=100)),
                ('opcion', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='traducciones', to='carta.opcionproducto')),
            ],
            options={
                'verbose_name': 'traducción de la opción',
                'verbose_name_plural': 'traducciones de la opción',
                'ordering': ['idioma'],
                'abstract': False,
                'constraints': [models.UniqueConstraint(fields=('opcion', 'idioma'), name='carta_opcion_traduccion_unica')],
            },
        ),
        migrations.CreateModel(
            name='ProductoTraduccion',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('idioma', models.CharField(choices=carta.models.idiomas_de_traduccion, max_length=10)),
                ('nombre', models.CharField(blank=True, help_text='Si queda vacío, se muestra el nombre en español.', max_length=150)),
                ('descripcion', models.TextField(blank=True, help_text='Si queda vacía, se muestra la descripción en español.', verbose_name='descripción')),
                ('producto', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='traducciones', to='carta.producto')),
            ],
            options={
                'verbose_name': 'traducción del producto',
                'verbose_name_plural': 'traducciones del producto',
                'ordering': ['idioma'],
                'abstract': False,
                'constraints': [models.UniqueConstraint(fields=('producto', 'idioma'), name='carta_producto_traduccion_unica')],
            },
        ),
        migrations.RunPython(columnas_a_filas, filas_a_columnas),
        migrations.RemoveField(
            model_name='categoria',
            name='nombre_en',
        ),
        migrations.RemoveField(
            model_name='grupoopcion',
            name='nombre_en',
        ),
        migrations.RemoveField(
            model_name='opcionproducto',
            name='nombre_en',
        ),
        migrations.RemoveField(
            model_name='producto',
            name='descripcion_en',
        ),
        migrations.RemoveField(
            model_name='producto',
            name='nombre_en',
        ),
    ]
