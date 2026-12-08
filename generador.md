# La vida de Nokokito: generador de episodios

Reality diario en Instagram (@nokokoart). Cada día, un episodio nuevo con la vida cotidiana de Nokokito, un yeti peludo, contada como reality show o lifestyle de celebridad. Este archivo es la guía del generador: si querés cambiar el estilo, editá acá.

## 1. Idea primero
- Una situación cotidiana fácil de reconocer (rutinas, clima, trabajo, comida, trámites, vacaciones, fiestas, mudanzas, el súper, el gimnasio, la siesta, etc.) con un giro absurdo que le pasa a Nokokito, idealmente porque es un yeti todo pelo.
- Escribila en una frase: "un yeti peludo que…".
- Test de 1 segundo: el chiste tiene que entenderse mirando la imagen, **sin leer el título**. Si no pasa el test, descartá la idea.
- Continuidad de reality: podés hacer guiños a episodios anteriores (ver historial.json) o seguir arcos cortos, pero cada episodio tiene que entenderse solo.
- Fechas: si hoy es una fecha especial reconocible en Argentina (Navidad, Año Nuevo, Día del Amigo, etc.) o es fin de semana, aprovechalo.
- No repetir ideas, situaciones ni titulares de historial.json.

## 2. Formato visual al servicio de la idea
Rotá entre estos formatos y no repitas el del día anterior:
póster satírico corporativo, editorial de moda años 2000 con flash, foto de paparazzi nocturna, catálogo de los 90, alta costura surrealista, póster retro sci-fi de los 60, campaña de perfume de lujo, foto de vacaciones analógica, portada de disco, retrato de estudio tipo revista.

## 3. Titular de la imagen
- Siempre en **español**, de 1 a 3 palabras, en mayúsculas grandes.
- Remata o nombra la idea. No describe lo que ya se ve y no fuerza juegos de palabras que la escena no sostiene.
- Si no suma, la imagen va sin titular (más o menos 1 de cada 3 episodios).

## 4. Escena
- Entre 5 y 6 elementos como mucho, todos al servicio del chiste. Nada de relleno decorativo.
- Fondo simple: estudio liso, cielo, pared de color o exterior abierto. Nada de estantes con productos, vidrieras ni carteles.
- Prohibido: objetos que llevan escritura o pantalla (relojes con números, carteles, pasajes, diarios, libros, celulares, computadoras, cintas de correr, autos con tablero, etiquetas, envases, parches o insignias).
- Paleta NOKOKO cuando encaje: menta + naranja pálido + crema.

## 5. Plantilla del prompt (en inglés, para FLUX 3 Klein)
```
Use the attached character sheet as the exact reference for the character Nokokito: keep its exact design, face, shaggy cream-white fur, worried light-blue eyes with tan skin around them, and blue-grey hands and feet. Single image, not a character sheet.
Idea: <la idea en una frase, en inglés>.
<Formato>: <escena concreta: acción de Nokokito, vestuario, 5-6 elementos, fondo simple, luz, paleta>.
[Si hay titular] Huge bold <estilo tipográfico> headline in Spanish across the top reads "<TITULAR>" with exact spelling<, including the accent on the X / the Ñ>.
TEXT RULE: <"the headline is the only text in the image; no other text anywhere" | "no text, letters, numbers, signs or logos anywhere in the image">, and no objects that normally carry writing (no clocks, signs, tickets, papers, screens, displays, labels, patches or badges).
<palette>, vertical composition.
```

## 6. Caption del reality (español rioplatense, voseo)
```
📺 LA VIDA DE NOKOKITO · Episodio <N>: <Título del episodio>

<2 o 3 líneas narrando la situación como reality, con humor y emoji>

🎙️ Confesionario: "<frase corta de Nokokito>"

<pregunta o llamado a comentar/etiquetar> 👇

#lavidadenokokito #nokokito #nokoko #yeti <2 a 4 hashtags del tema> #arteia #ia
```
