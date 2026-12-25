# Guía de administrador de Repanier

Esta guía explica, con ejemplos prácticos, cómo usar la interfaz de administración de Repanier en el día a día: configurar el grupo, gestionar socios y productores, preparar ofertas, usar la caja, facturar, exportar y comunicar.

## Repanier está pensado para tres casos de uso diferentes

Desde el principio, Repanier está diseñado para adaptarse a distintas formas de funcionar. La elección del **modo contable** (Configuración > Modo contable) determina qué funciones están activas: saldos de socios, cuenta bancaria, pagos a productores, o simplemente gestión de pedidos. Elija el modo que corresponda a su realidad.

| Modo contable | A quién va dirigido | Qué gestiona Repanier | Ejemplo concreto |
| --- | --- | --- | --- |
| **Grupo de compra con caja / cuenta bancaria común** Contabilidad completa | Grupos de compra, cooperativas de consumo, GASAP/CSA, donde los socios pagan en un fondo común y el grupo paga a los productores. | Saldos de socios, movimientos bancarios, pagos a productores, facturas, cuotas, envases, exportaciones contables. | *El grupo de compra del barrio*: los socios ingresan 50 € por adelantado en su cuenta. Cada semana, sus pedidos se descuentan de su saldo. El coordinador registra las transferencias recibidas y paga a los productores basándose en las facturas generadas por Repanier. |
| **Productor en venta directa** Sin caja central, pago al productor | Productor, granja, panadería o artesano que vende directamente a sus clientes, sin caja común del grupo. | Catálogo, pedidos, preparación, totales por pedido; sin cuenta bancaria central ni saldos de socios gestionados por el grupo. El pago lo cobra directamente el productor. | *La Granja del Huerto*: los clientes piden sus cestas de verdura online antes del jueves. El productor prepara los pedidos y cobra a cada cliente en la entrega (efectivo, QR, transferencia directa). Repanier sirve para organizar los pedidos, no para gestionar una caja común. |
| **Pedidos simples sin seguimiento contable** Solo organización de pedidos | Grupos, escuelas, asociaciones o colectivos que solo quieren organizar pedidos o listas, sin seguimiento financiero en Repanier. | Catálogo, ofertas, pedidos, listas de preparación, comunicaciones. Sin saldos, sin movimientos bancarios, sin facturación contable. | *La asociación de familias*: organiza un pedido grupal de material o queso. Los participantes piden a través de Repanier, el organizador obtiene la lista de pedidos, paga al proveedor y gestiona el cobro fuera de Repanier. |

> **Buen reflejo:** configure el modo contable desde la puesta en marcha del grupo en **Gestionar > Parámetros... > Configuración**. Influye en los menús, los campos visibles y los flujos de facturación. En caso de duda, pida consejo antes de cambiar de modo en un grupo existente.

## Introducción

Repanier ayuda a un grupo de compra a gestionar su funcionamiento: catálogo de productores, pedidos de socios, preparación, distribución, envases, facturación y comunicación. La interfaz de administración está disponible a través del menú **Gestionar** en la barra de Django CMS, visible para los usuarios autorizados.

> **Ejemplo:** antes de una distribución, el equipo prepara la oferta, los socios hacen pedidos, y luego la caja se usa para corregir las cantidades realmente entregadas antes de facturar.

## Acceso y roles

Las acciones visibles dependen del rol del usuario conectado (casillas en Gestionar > Equipo de gestión). Los roles son combinables en una misma persona.

| Rol | Acceso |
| --- | --- |
| **Administrador/a de Repanier** | Toda la administración de Repanier, incluido el equipo de gestión y la configuración — salvo la revisión de duplicados de productos y los alias de productos (solo superusuario de Django) y la cuenta bancaria (ver más abajo). |
| **Responsable de pagos** | Facturación, caja, movimientos bancarios, exportaciones contables, configuración (salvo cuenta bancaria). |
| **Responsable de ofertas** | Preparación de ofertas, seguimiento de pedidos, caja, informe de duplicados, configuración (salvo cuenta bancaria). |
| **Responsable del catálogo de productos** | Solo productores, productos y sus etiquetas (modo de producción, departamento), además del informe de duplicados. |

Notas:

- Equipo de gestión: la lista sigue siendo visible en lectura para todo el equipo de gestión; solo el administrador/a de Repanier puede editarla.
- Revisión de duplicados de productos y alias de productos: solo superusuario de Django (en desarrollo). El informe «buscar duplicados» sigue abierto a todos los roles anteriores.
- Cuenta bancaria: se muestra en solo lectura en la pantalla de configuración; solo se configura mediante REPANIER_SETTINGS_BANK_ACCOUNT en el archivo .ini del sitio y reinicio del servidor.
- Todos los miembros del equipo de gestión tienen además acceso al CMS (páginas, menús y contenidos del sitio): no hace falta un rol webmaster separado. El superusuario de Django tiene acceso a todo.
## Panel de control

El panel de control ofrece una vista rápida del grupo: alertas prioritarias, finanzas, socios y dinámica del grupo. Cada tarjeta enlaza a una lista o pantalla específica.

> **Ejemplo:** antes de una distribución, abre el panel para comprobar si hay socios deudores, cuotas caducadas o una permanencia pendiente de facturar.

### Cómo leer las cifras financieras

La foto más fiable se toma en la **misma fecha de corte**: después de la facturación, cuando todos los movimientos bancarios hasta esa fecha han sido registrados. Las compras aún no facturadas están "pendientes" (futuro) y no forman parte de esta foto.

| Indicador | Qué significa | Qué comprobar |
| --- | --- | --- |
| **Saldo bancario (ancla)** | Último total bancario registrado en Repanier en la fecha de corte. | Punto de referencia bancario. Todos los movimientos bancarios deben estar registrados hasta esta fecha. |
| **Total de saldos de miembros** | Suma de los saldos de todos los miembros (sin el grupo). | Positivo = el grupo debe este importe al miembro. Negativo = el miembro debe este importe al grupo. |
| **Importe estimado del grupo (convención)** | Saldo bancario (ancla) − total de saldos de miembros. | Convención de referencia del grupo cuando se aplica de forma constante la misma regla de corte. No es un importe para distribuir automáticamente. |
| **Proyección prudente tras la facturación** | Importe estimado del grupo menos las compras de consumidores aún no facturadas. | Referencia prudente: tiene en cuenta pedidos ya realizados pero aún no facturados. |

> **Importante:** use siempre la misma fecha de corte (después de facturar, banco registrado). Mantenga separadas las compras no facturadas. Si hay diferencia, compruebe banco, saldos de miembros y pagos a productores. Esta referencia también indica el margen del grupo para gastos comunes (sitio web, local, imprevistos, eventos, etc.) y se basa en la confianza del grupo en el tesorero y en Repanier (descargo).

### Alertas y pedidos

El panel también muestra una sección **Pedidos**:

| Indicador | Qué significa | Qué comprobar |
| --- | --- | --- |
| **Diferencias de precio a validar** | Productos activos cuyo precio de catálogo difiere del último precio facturado. | Abrir la lista filtrada, comprobar el precio y hacer clic en **Aplicar** si el nuevo precio debe convertirse en el precio de catálogo. |
| **Productos nunca vendidos** | Productos activos nunca vendidos en una permanencia enviada/facturada/archivada. | Comprobar si deben seguir en oferta, corregirse o desactivarse. |

## Configuración

Menú: **Gestionar > Parámetros... > Configuración**. Es el centro de ajustes del grupo.

### Secciones principales

| Sección | Qué se configura | Ejemplo concreto |
| --- | --- | --- |
| General | Nombre del grupo, correo, etiqueta mostrada, sitio de inicio. | Nombre: *Grupo de compra del barrio*; correo: *<contacto@gasap.be>*. |
| Modo de funcionamiento y opciones progresivas | Modo contable, grupos, facturación por cesta, envases, preparación móvil. | Activar envases si gestiona botellas retornables. |
| Pedidos y participación | Visualización anónima, quién es quién, participación, cierre automático, recordatorio, texto de inscripción. | Cierre automático martes 20:00 con recordatorio 24 h antes. |
| Cuota | Importe, duración, fecha de cuota obligatoria. | 20 € por 12 meses, obligatoria desde 01/01/2027. |
| Pagos y facturación | Cuenta bancaria, moneda, número de IVA. | IBAN del grupo y moneda EUR. |
| Correos de apertura / pedido | Plantillas de correo enviadas a socios, productores y equipo. | Añadir "Traigan sus envases" al correo de apertura. |

> **Cuota obligatoria:** en la fecha elegida, durante la primera facturación correspondiente, los socios activos que deben la cuota serán facturados aunque no hayan hecho un pedido. Ejemplo: una cuota anual obligatoria desde 01/01/2027 se aplica en la primera facturación a partir de esa fecha.

## Parámetros

Menú: **Gestionar > Parámetros...**. Estas listas estructuran el funcionamiento diario.

| Elemento | Utilidad | Ejemplo |
| --- | --- | --- |
| Tareas | Roles de permanencia a repartir entre socios. | Recepción, preparación, distribución, limpieza. |
| Etiquetas | Modos de producción o etiquetas visibles en productos. | Ecológico, local, comercio justo. |
| Secciones | Clasificación de productos para facilitar pedido y preparación. | Frutas y verduras, panadería, despensa. |
| Puntos de entrega | Lugares de recogida/entrega o grupos, según configuración. | Centro social, escuela, depósito del martes. |
| Registro de correos | Histórico técnico de correos enviados por Repanier. | Comprobar si el correo de apertura se envió a un socio. |

## Equipo de gestión

Menú: **Gestionar > Equipo de gestión**. Cree cuentas de coordinadores, asigne derechos (administrador/a de Repanier, responsable de pagos, responsable de ofertas, responsable del catálogo de productos, otra responsabilidad) e indique quién puede ser contactado. La edición de esta lista está reservada al administrador/a de Repanier.

> **Ejemplo:** crear una cuenta "Caja martes" con acceso a la gestión de pedidos para la persona que recibe a los socios y registra las devoluciones de envases.

## Clientes y grupos

Menús: **Gestionar > Clientes** y opcionalmente **Grupos**.

### Ficha de socio

- **Identidad y contacto**: nombre, correo, teléfono, nombre corto de cesta.
- **Acceso a pedidos**: activar o desactivar la posibilidad de pedir.
- **Participación**: seguimiento de tareas/permanencias según su organización.
- **Saldo y cuota**: visibles según el modo contable.

### Ejemplos

- **Nuevo socio:** crear la ficha, verificar el correo, definir el nombre corto de cesta y luego activar el pedido.
- **Socio inactivo:** desactivar el pedido en lugar de eliminar la ficha, para conservar el histórico.
- **Grupo:** usar un grupo para una entrega común o un pedido colectivo, con el punto de entrega adecuado.

### Gestión de grupos

Los grupos permiten organizar a los socios que piden o se entregan juntos. Según la configuración, un grupo también puede estar vinculado a un punto de entrega.

| Acción | Por qué | Ejemplo |
| --- | --- | --- |
| Crear un grupo | Reunir socios con un funcionamiento común. | Grupo "Escuela del centro" para familias que recogen cestas en la escuela. |
| Activar/desactivar un grupo | Conservar el histórico mientras se pausa su uso. | Desactivar un punto de recogida no usado en verano. |
| Asignar socios | Asociar socios al grupo de entrega/pedido correcto. | María y Pablo pertenecen al grupo "Centro social". |
| Definir responsable / info de entrega | Precisar quién recibe la información y cómo se organiza la entrega. | El responsable del grupo recibe el resumen de pedidos del punto de recogida. |

### Gestión de puntos de entrega

Los puntos de entrega se usan cuando una permanencia funciona con lugares de recogida o entrega. Permiten organizar la preparación y distribución por lugar.

- **Activar la función:** en *Configuración*, active la opción de grupos/puntos de entrega si su organización lo necesita.
- **Crear o verificar puntos:** menú **Gestionar > Parámetros... > Puntos de entrega**.
- **Vincular un grupo si es necesario:** un punto de entrega puede asociarse a un grupo para simplificar la gestión. Un punto vinculado a un grupo está reservado a los miembros de ese grupo.
- **Punto público « À confirmer »:** cuando una permanencia usa puntos de entrega, Repanier garantiza que al menos un punto público (sin grupo) quede disponible para los socios que no pertenecen a un grupo. Si no hay ningún punto público, se añade automáticamente « À confirmer ».
- **Usar en permanencias:** cuando una permanencia usa puntos de entrega, los socios eligen su punto según las reglas previstas (en la pantalla de pedido o en « Mi cesta »).

> **Ejemplo:** su grupo distribuye el martes en el "Centro social" y el jueves en la "Escuela". Crea dos puntos de entrega. En las permanencias correspondientes, los pedidos se preparan y siguen por punto de entrega, evitando mezclas de cestas.

## Pasaporte Repanier

El **Pasaporte Repanier** permite a un socio de la familia de sitios Repanier acceder más fácilmente a otro sitio de la misma familia, sin tener que volver a crear todo. Es útil cuando un socio participa en varios grupos que usan Repanier.

### ¿Para qué sirve?

- **Simplificar el acceso:** un socio ya conocido en su sitio de origen puede usar su pasaporte para acceder a otro sitio de la familia.
- **Evitar dobles registros:** el sitio de origen puede transmitir la información de perfil necesaria, según las reglas del pasaporte.
- **Facilitar la acogida de socios de otro grupo:** un grupo puede aceptar socios que llegan por pasaporte.

### La opción "Acepta socios que llegan con el pasaporte Repanier"

Este ajuste se encuentra en la ficha **Grupo**. Determina si un grupo acepta socios que llegan mediante el Pasaporte Repanier desde otro sitio de la familia.

| Opción | Efecto | Ejemplo |
| --- | --- | --- |
| Opción activada | El grupo acepta socios que llegan por pasaporte. Un socio reconocido por el pasaporte puede colocarse en este grupo según la configuración del sitio de origen/grupo espejo. | El grupo "Socios GasAth" acepta socios procedentes de otro sitio Repanier de la familia. |
| Opción desactivada | El grupo no acepta automáticamente estas llegadas por pasaporte. | Un grupo interno o temporal no desea recibir socios por pasaporte. |

### Impacto a prever

- **Acogida de socios:** activar la opción permite que un grupo sea punto de entrada para socios de otro sitio Repanier.
- **Organización interna:** verifique que el grupo elegido corresponda al público esperado.
- **Seguimiento administrativo:** como con cualquier nuevo socio, verifique después sus datos de contacto, derecho a pedir y asignación al grupo/punto de entrega correcto.

### Cómo configurarlo

1. Vaya a **Gestionar > Grupos** (si los grupos están activados).
2. Abra el grupo que debe acoger a los socios que llegan por pasaporte.
3. Marque **Acepta socios que llegan con el pasaporte Repanier**.
4. Guarde.
5. Pruebe con un socio afectado: el acceso por pasaporte debe dirigirlo al sitio/grupo previsto.

> **Ejemplo:** un socio del "Sitio A" participa ocasionalmente en el "Sitio B". Si el "Sitio B" tiene un grupo espejo configurado para aceptar socios por pasaporte, el socio puede acceder más fácilmente y quedar vinculado al grupo previsto, sin recrear manualmente toda su ficha.

> **Buen reflejo:** active esta opción solo en los grupos destinados a recibir a estos socios. Verifique luego los derechos de pedido y los datos de contacto en su primera llegada.

## Productores

Menú: **Gestionar > Productores**. Cada productor agrupa sus productos, condiciones y facturas.

| Campo / opción | Para qué sirve | Ejemplo |
| --- | --- | --- |
| Perfil y descripción | Presentar al productor a los socios. | "Granja del Huerto — manzanas, zumo y compotas". |
| Activo / inactivo | Ocultar un productor que temporalmente no entrega. | Desactivar al horticultor en invierno. |
| Factura por cesta | Facilitar preparación/facturación por socio para algunos productores. | Panadería: preparar una bolsa por socio en lugar de por producto. |
| Datos de contacto | Contactar rápidamente al productor en caso de ajuste. | Teléfono para llamar si la cantidad entregada difiere. |

## Productos y tipos de producto

Menú: **Gestionar > Productos**. El catálogo de productos es la base de las ofertas. En una permanencia, estos productos se proponen luego a los socios.

### Tipos de producto habituales

| Tipo | Cuándo usarlo | Ejemplo |
| --- | --- | --- |
| Pieza / unidad | Producto vendido por unidad. | Una baguette, un tarro de mermelada, un jabón. |
| Kg | Producto vendido por peso. | Patatas a 2,80 €/kg, queso por peso. |
| Pieza por kg | Vendido por pieza pero facturado según el peso real. | Un pollo estimado en 1,8 kg, facturado al peso real entregado. |
| Litro | Producto vendido por volumen. | Leche cruda a 1,60 €/L. |
| Pieza mostrada por kg / litro | El precio se muestra por kg o litro, pero el pedido es por pieza. | Yogur vendido por bote, precio mostrado por kg para comparar. |
| Envase / devolución | Envase retornable vinculado a un productor. | Envase de botella de vidrio 0,50 €. |
| Cuota | Cuota de adhesión del grupo. | Cuota anual 20 €. |
| Gasto de transporte / servicio | Gasto añadido al pedido según su organización. | Contribución de transporte 1,00 € por entrega. |

### Puntos prácticos

- **Precio y stock editables en la lista:** en la lista de productos, el precio de productor y el stock se modifican directamente en la fila (guardado automático al cambiar). Sin botón global «Guardar».
- **Diferencia de precio facturado:** si el último precio facturado (permanencia enviada/facturada/archivada) difiere del precio de catálogo, la lista muestra la diferencia y un botón **Aplicar** para actualizar el catálogo. Esta acción es explícita y no modifica las ofertas abiertas.
- **Nunca vendido:** la indicación «Nunca vendido» aparece cuando el producto aún no se ha vendido en una permanencia enviada/facturada/archivada.
- **Vista previa «Visto por los miembros»:** en la ficha del producto (bloque Precio y unidad), una vista previa muestra el nombre del producto y las opciones de cantidad que verán los miembros. Se actualiza automáticamente al cambiar nombre, precio, unidad, mín./paso, stock, etc. Para un envase/consigna, el IVA no es aplicable (oculto).
- **Visualización de la lista:** un selector permite elegir el número de productos por página (25/50/100/200).
- **Decimales:** las cantidades permitidas se adaptan al tipo de producto. Ejemplo: un producto por kg puede aceptar 1,250 kg; un producto por pieza se expresa en unidades enteras.
- **Producto inactivo:** desactive un producto de temporada en lugar de eliminarlo.
- **Envase:** vea la sección dedicada más abajo, ya que su comportamiento en caja es específico.

> **Ejemplo:** para manzanas vendidas por peso, elija *Kg*, precio 2,80 €/kg, cantidad mínima 0,500 kg. Para una tarta vendida por unidad, elija *Pieza*, precio 8,50 €, paso 1.

## Permanencias / ofertas

Menús: **Gestionar > Ofertas en preparación** e **Histórico de ofertas**. Una permanencia es un periodo de pedido/distribución.

### Ciclo de vida

| Etapa | Qué ocurre | Ejemplo |
| --- | --- | --- |
| En preparación | Crear la permanencia, elegir productores, productos, fechas y mensajes. | Preparar la distribución del martes 12 de mayo. |
| Abierta | Los socios hacen pedidos. | Pedidos abiertos hasta el domingo 20:00. |
| Cerrada / enviada | Pedidos bloqueados para preparación; se ajustan las cantidades reales. | El horticultor entregó solo 8 lechugas en lugar de 10. |
| Facturada / archivada | Se generan facturas y la permanencia pasa al histórico. | Se actualizan los saldos de socios y productores. |

### Acciones frecuentes

- **Duplicar una oferta:** útil para reutilizar la estructura de una semana a otra.
- **Añadir un imprevisto:** registrar un producto olvidado o una venta de última hora en la caja.
- **Marcar como no entregado:** indica que un producto pedido no fue entregado, manteniendo la traza del pedido.

### Confirmación del pedido

Cuando el miembro pulsa « Confirmar mi cesta », Repanier registra una confirmación con fecha y hora de la cesta tal como estaba en ese momento (técnicamente un « sello »: el término queda reservado a la documentación, el miembro habla de cesta confirmada). Es la prueba consultable en Repanier — no el correo. Las cantidades confirmadas forman un suelo: mientras los pedidos estén abiertos, el miembro todavía puede aumentar sus cantidades, pero ya no reducirlas.

Cualquier modificación de la cesta por parte del miembro (cantidades, punto de entrega, franja horaria) anula la confirmación de las nuevas cantidades — las cantidades confirmadas anteriormente siguen reservadas — y el miembro debe confirmar de nuevo. Al reabrir los pedidos, las confirmaciones existentes se conservan y se vuelven a firmar en nombre del responsable si el contenido cambió. En la pantalla de compras, cada modificación de un responsable revalida la confirmación (al alza y a la baja); la casilla « Confirmar esta cesta después de guardar » también permite forzar la validación de una cesta aún sin confirmar.

La prueba se descarga dondequiera que aparezca la insignia « Cesta confirmada el … »: botón « Descargar mi confirmación (Excel) » en el cuadro de confirmación del miembro y en su historial de cestas (en un sitio sin confirmación obligatoria, el botón se llama « Descargar mi cesta (Excel) »). En la administración, el estado de confirmación y la huella del sello son visibles en la ruta de navegación de la pantalla de compras; cada confirmación queda registrada (fecha y hora, autor, sello, contenido confirmado).

### Listas de pedidos (xlsx)

Al cerrar los pedidos, Repanier genera una vez las listas de pedidos Excel (xlsx) de la permanencia. Siguen disponibles:

- mediante el botón «Acceder a las listas de preparación para hacer mi tarea» del correo de cierre;
- en la página de listas de pedidos de la permanencia (`/repanier/permanence/<id>/exports/`), reservada a los miembros con una tarea en esa permanencia y al equipo de coordinación;
- bajo el selector de tarea del miembro, en la página de tareas;
- desde la página de preparación móvil, tras el cierre.

El enlace de descarga es válido durante **30 días** y no requiere iniciar sesión. Si los pedidos se reabren o la permanencia se anula, la lista almacenada deja de servirse: se vuelve a generar en el próximo cierre.

### Reenvío manual de los correos a los productores

En el cierre, cada productor de la permanencia recibe automáticamente un correo con un **botón de descarga** de su hoja de pedido: sin adjunto (correos más ligeros, mejor entregabilidad) y el documento descargado siempre está actualizado, regenerado a petición. Si el servicio de envío de correos está temporalmente saturado (cuota del proveedor superada), los correos se conservan pero se entregan con retraso. Para no esperar:

1. Abra **Gestionar → Informe / listas**, seleccione la permanencia (el botón « Correos a los productores » solo aparece durante el cierre — paso 2 — o una vez cerrados los pedidos) y, en la tarjeta **Pedidos a productores**, haga clic en **Correos a los productores**: la lista de correos de cierre se abre, ya filtrada para esa permanencia.
2. Cada línea de productor ofrece un **reenvío manual**:
   - **Abrir mi correo**: su cliente de correo se abre con el destinatario, el asunto y el mensaje ya redactados. El texto explica al productor que el correo se le envía por adelantado y que quizá reciba más tarde el correo original, idéntico, que podrá ignorar;
   - **Descargar el archivo xlsx**: la hoja de pedido del productor, regenerada a petición. El correo del productor ya contiene este mismo botón; el enlace es válido durante 30 días.

El estado de recepción de cada correo (enviado, entregado, error…) es visible en la misma lista.

### Seguimiento de las descargas de los productores

Cada descarga de una hoja de pedido mediante el enlace firmado queda registrada:

- en **Ofertas en preparación**, un **punto verde** aparece junto al nombre de cada productor que ya recuperó su documento (pase el ratón para ver la fecha y la hora). La ausencia de punto identifica a los productores que hay que recordar: para eso sirve el reenvío manual de arriba;
- en el **panel**, la tarjeta "Descargas de las hojas de pedido" muestra, por día de la semana y franja de 2 horas, el momento de la primera descarga de cada productor (90 días rodantes). Un pico a última hora o el fin de semana sugiere retrasar la hora de cierre.

## Fusionar permanencias

La fusión permite integrar una permanencia origen en una permanencia destino. Sirve principalmente para **agrupar varias ofertas o entregas en una sola permanencia de preparación** antes de la preparación efectiva.

### ¿Por qué usarla?

- **Agrupar pedidos:** por ejemplo dos permanencias pequeñas o dos entregas que preparar juntas.
- **Simplificar la preparación:** una lista de preparación, una caja, una facturación.
- **Ahorrar tiempo:** evitar tratar dos permanencias separadas cuando la distribución es común.

### ¿Cómo funciona?

1. Abra la permanencia destino en **Ofertas en preparación**.
2. Elija la acción de fusión y seleccione la permanencia origen.
3. Compruebe el resumen mostrado y confirme.

| Situación | Resultado |
| --- | --- |
| El mismo producto existe en ambas permanencias | Las cantidades se suman en la permanencia destino. |
| Un producto existe solo en la permanencia origen | Se mueve a la permanencia destino. |
| Ambas permanencias tienen pedidos de socios | Los pedidos se agrupan en el destino. |

### Consecuencias importantes

- **La permanencia origen se elimina** tras una fusión correcta.
- **La fusión está pensada antes de la preparación efectiva.** Úsela con cuidado.
- **La fusión puede bloquearse** si los datos son incompatibles: estados incompatibles, modos de entrega diferentes, permanencia ya facturada/archivada, cadena de pago dividida, conflictos de puntos de entrega, etc.
- **Compruebe siempre el destino tras la fusión:** productores, productos, cantidades, puntos de entrega y totales.

> **Ejemplo:** creó por error "Entrega queso martes" y "Entrega verdura martes". Puede fusionar la segunda en la primera antes de la preparación: pedidos y cantidades se agrupan, y luego gestiona una sola permanencia.

## Preparación y caja

La caja es la pantalla de trabajo para una permanencia cerrada. Aquí el equipo registra lo que se entregó realmente, prepara la facturación y gestiona los envases.

### Tomar en mano la caja: paso a paso

1. **Abrir la permanencia correspondiente.** Desde el histórico o la caja, seleccione la permanencia a tratar.
2. **Elegir un productor en el panel izquierdo.** Cada tarjeta de productor muestra contadores útiles (productos/socios y envases).
3. **Abrir el modo correcto.** Haga clic en *Productos* o *Socios* según la visualización, o en *Envases* para las devoluciones.
4. **Comprobar cantidades.** Compare el pedido y lo que se entregó realmente.
5. **Usar las acciones adecuadas.**

 *Ajustar*: corregir una cantidad o precio si es necesario.

6. *No entregado*: el producto no se entregó; la cantidad facturada pasa a cero pero el pedido sigue visible para trazabilidad.
7. *No devuelto*: el envase no se devolvió; misma lógica de trazabilidad.
8. *Añadir imprevisto*: registrar un producto no previsto inicialmente.
9. **Comprobar totales.** Antes de facturar, verifique diferencias, envases y comentarios.

### Entender la pantalla

| Zona | Rol | Ejemplo |
| --- | --- | --- |
| Panel izquierdo | Lista de productores a tratar, con contadores y botones. | "Quesero — Productos (8) — Envases (2)". |
| Panel derecho | Detalle del productor seleccionado: productos, socios o envases. | Lista de socios que pidieron pan para ajustar cantidades. |
| Desplazamiento independiente | Mantiene visible la lista de productores mientras se desplaza el detalle. | Recorrer 20 líneas de producto sin perder el productor seleccionado. |

> **Ejemplo completo:** en la distribución, el productor "Hortelano" entregó 9 manojos de zanahorias en lugar de 10. En la caja, abra "Hortelano", haga clic en *Productos*, ajuste la cantidad facturada. Si un producto no llegó en absoluto, use *No entregado*: el socio no será facturado por él, pero el pedido original sigue visible.

> **Modificar una cantidad o un importe:** durante un ajuste, cambiar la cantidad recalcula automáticamente el importe (cantidad × precio unitario). Para productos por peso/volumen (kg, L, pieza por kg), cambiar el importe también recalcula la cantidad. La regla de tres solo está disponible cuando hay más de una línea y todas son productos por peso/volumen. Mientras el ajuste no se guarde, se muestra un mensaje de aviso y el marco se vuelve amarillo.

## Envases / devoluciones

Los envases permiten gestionar embalajes retornables (botellas, tarros, cajas...) durante la distribución. Un envase está vinculado a un **productor** y a un **valor de envase**.

### Cómo crear un envase

1. Cree un producto en el productor correspondiente.
2. Elija el tipo **Envase / devolución**.
3. Introduzca el valor del envase como importe positivo. Ejemplo: `0,50` € por una botella.
4. Guarde. Este producto se usará en la caja para registrar devoluciones.

### Cómo funcionan las devoluciones en la caja

- La devolución se hace por **productor**: no está vinculada a un producto vendido específico.
- La cantidad devuelta se introduce normalmente. Ejemplo: 2 botellas devueltas.
- El importe del envase aparece como **deducción** en la factura del socio, para que el reembolso sea comprensible.
- Si el envase no se devolvió, use **No devuelto**: la traza se mantiene, sin facturar la deducción.

### Ejemplos

| Situación | Registro | Resultado |
| --- | --- | --- |
| María devuelve 2 botellas de 0,50 € | Caja > productor > Envases > botella 0,50 € > cantidad 2 | 1,00 € de deducción en la factura de María. |
| Pablo debía devolver un tarro pero no lo trajo | Usar *No devuelto* | Sin deducción, pero la situación queda trazada. |
| Un productor no tiene producto de envase en la oferta | La caja puede añadir el productor/envase necesario durante el tratamiento | La devolución puede registrarse sin bloquear la distribución. |

> **Recuerde:** los envases no son productos pedidos como los demás. Sirven para registrar devoluciones y hacer clara la factura para el socio.

## Facturación y cierre

La facturación convierte la preparación validada en facturas y movimientos contables. Antes de facturar, tómese tiempo para comprobar la caja.

### Lista de verificación antes de facturar

- Las cantidades facturadas corresponden a las entregas reales.
- Los productos faltantes están marcados como **No entregado**.
- Los envases no devueltos están marcados como **No devuelto**.
- Los imprevistos se han introducido para el socio y productor correctos.
- Las cuotas eventuales son correctas, incluso cuando se aplica una cuota obligatoria.

> **Ejemplo:** si un socio pidió 3 quesos pero recibió solo 2, corrija la cantidad facturada antes de facturar. De lo contrario, la factura será incorrecta y requerirá una regularización.

## Movimientos bancarios

Menú: **Gestionar > Movimientos bancarios** (visible según el modo contable). Esta pantalla sirve para registrar pagos, reembolsos, correcciones y otros movimientos vinculados a las cuentas.

- **Pago de un socio:** registrar un ingreso para aumentar su saldo.
- **Reembolso:** registrar un movimiento de salida con una nota clara.
- **Control:** comprobar que un pago recibido en el banco corresponde al socio afectado.

> **Ejemplo:** María transfiere 50 € a la cuenta del grupo. Se registra el movimiento para que su saldo refleje este pago.

## Exportaciones

Menú: **Gestionar > Exportaciones**. Las exportaciones proporcionan archivos Excel para preparar, controlar, facturar o analizar la actividad. Las exportaciones disponibles dependen del modo contable y de los filtros seleccionados.

### Catálogo / Oferta

| Exportación | Para qué sirve | Ejemplo |
| --- | --- | --- |
| Tarifas clientes | Lista de precios para clientes de uno o varios productores, opcionalmente limitada a una permanencia. | Enviar al coordinador la lista de precios del panadero de la semana. |
| Oferta en la pantalla de pedido | Exportación de la oferta tal como se propone para una permanencia. | Conservar una traza Excel de la oferta abierta a los socios. |

### Preparación / Pedidos

| Exportación | Para qué sirve | Ejemplo |
| --- | --- | --- |
| Pedidos de socios | Pedidos por socio para una permanencia. | Imprimir cestas para preparar la distribución. |
| Pedidos de productores | Pedidos por productor para una permanencia. | Enviar al horticultor el resumen de cantidades pedidas. |
| Lista de compras (permanencia) | Lista de preparación/compra editable en Excel, luego reimportable antes de facturar. | Corregir en masa las cantidades entregadas en Excel y reimportar el archivo. |

### Facturación / Contabilidad

| Exportación | Para qué sirve | Ejemplo |
| --- | --- | --- |
| Informe de socio | Histórico completo de un socio: contacto, saldo, facturas contabilizadas, detalles y elementos en curso. | Responder a un socio que pide el detalle de su saldo. |
| Informe de productor | Histórico completo de un productor: contacto, saldo, facturas contabilizadas, ventas y elementos en curso. | Verificar el importe debido a un productor en el periodo. |
| Informe contable (permanencia) | Informe combinado para una permanencia facturada: banco, facturas, stock según corresponda. | Controlar el cierre contable de una permanencia. |

### Análisis / Control

| Exportación | Para qué sirve | Ejemplo |
| --- | --- | --- |
| Compras por socio | Análisis de compras por socio, con filtros año/permanencia/productor/grupo/estado. | Ver cuánto compró un socio en el año. |
| Compras por productor | Análisis de compras por productor, con los mismos filtros. | Medir el volumen comprado a un productor en un trimestre. |
| Traza de preparación | Eventos de preparación y recibos de envases, útiles para control. | Encontrar quién registró una devolución de envases o un ajuste. |

> **Consejo:** empiece seleccionando una permanencia o un año, luego afine con filtros. Las exportaciones indican qué filtros se tienen en cuenta y cuáles se ignoran.

## Correos, plantillas y registro

### Registro de correos: ¿por qué y para qué?

El **registro de correos** (Parámetros > Registro de correos) conserva una traza técnica de los correos enviados por Repanier. Sirve para:

- **Verificar un envío:** saber si se emitió un correo de apertura, pedido o recordatorio.
- **Diagnosticar un problema:** cuando un socio dice "no recibí nada", el registro ayuda a verificar el envío en el lado de Repanier.
- **Conservar una traza:** útil para el equipo de coordinación, especialmente cuando cambian los voluntarios.

> **Ejemplo:** un socio no recibió el correo de apertura. Consulta el registro de correos: si el correo está presente, el problema probablemente está en el buzón del socio (spam, dirección incorrecta); si está ausente, hay que verificar la configuración o el disparador de envío.

### Correo de apertura: ¿quién lo recibe?

El correo de apertura de una permanencia se envía a los socios **suscritos** que **pueden encargar**, que no representan al grupo de compra, que superan el filtro «**lectores**» (al menos un correo de apertura abierto en los últimos 180 días, o conexión en los últimos 60 días, o alta en los últimos 90 días, o tarea en la permanencia, o un encargo en una de estas permanencias) y que **no tienen ningún encargo en esa permanencia posterior a su última apertura**: un socio que ya encargó ya vio la oferta actual. En una reapertura, la «última apertura» se registra de nuevo: los compradores del ciclo anterior superan por tanto el filtro (puerta «encargo») y reciben el correo para poder modificar su encargo; solo se excluyen los encargos posteriores a la reapertura.

Varias permanencias abiertas en el mismo hueco (8:00 / 17:00) se **fusionan en un único correo por socio** (un bloque por permanencia). El envío diferido lo gestiona la tarea programada `send_opening_mail_batch`.

> **Si un socio dice que ya no recibe los correos de apertura:** consulte primero el registro de correos y luego las salidas del socio (conexión reciente, alta reciente, tarea en la permanencia) **antes** de tocar su suscripción.

### Cierre automático de pedidos y recordatorio

El cierre automático cierra los pedidos a una fecha/hora prevista, sin intervención manual de último momento. Se configura en **Configuración** (hora de cierre automático y plazo de recordatorio).

| Ajuste | Efecto | Ejemplo |
| --- | --- | --- |
| Hora de cierre automático | La permanencia se cierra automáticamente a la hora prevista. | Cierre martes 20:00: después de las 20:00, los socios ya no pueden pedir. |
| Horas antes del cierre para el recordatorio | Repanier puede enviar un recordatorio antes del cierre a los socios afectados. | Con 24 h, se prevé un recordatorio el día anterior para los socios que aún no han pedido. |

**Impacto en el correo de apertura:** cuando el cierre automático y el recordatorio están activos, el correo de apertura puede incluir la fecha de cierre (`{{ closing_datetime }}`) y un enlace/botón de recordatorio (`{{ reminder_link }}`). El socio puede pedir que se le recuerde.

**Impacto en el correo de recordatorio:** el recordatorio está pensado para ser útil sin ser intrusivo: se envía a los socios que aún no han realizado un pedido antes del cierre. Un socio que ya ha pedido no necesita que se le recuerde. Esto evita correos innecesarios y hace los recordatorios más eficaces.

> **Ejemplo:** la permanencia cierra el martes a las 20:00, recordatorio configurado 24 h antes. El lunes a las 20:00, Repanier envía un recordatorio a los socios que aún no han pedido. María, que ya pidió el domingo, no recibe este recordatorio.

### Etiquetas en las plantillas de correo

Las plantillas de correo se configuran en **Configuración**. Las etiquetas entre `{{ ... }}` son reemplazadas automáticamente por Repanier en el momento del envío. Puede colocarlas en el texto para personalizar el mensaje. Para casos avanzados, también puede usar condiciones, por ejemplo ` if payment_needed ... endif `.


<!-- email-tag-docs:begin -->
#### Correo de apertura de pedidos

| Balise | Ce qu'elle affiche | Exemple d'usage |
| --- | --- | --- |
| `{{ permanence_link }}` | Enlace clicable a la permanencia / pedido. | "Los pedidos para {{ permanence_link }} están abiertos." |
| `{{ offer_description }}` | Descripción/mensaje de la oferta de la permanencia. | Mostrar un mensaje especial: "Atención, distribución aplazada." |
| `{{ offer_detail }}` | Detalle de los productos ofrecidos. | Añadir la lista de productos bajo el mensaje de apertura. |
| `{{ offer_recent_detail }}` | Nuevos productos o elementos recientes. | "Novedades: {{ offer_recent_detail }}". |
| `{{ offer_producer }}` | Lista de productores presentes en la oferta. | "Esta semana: {{ offer_producer }}." |
| `{{ closing_datetime }}` | Fecha y hora de cierre automático, si está configurado. | "Pida antes de {{ closing_datetime }}." |
| `{{ exports_link }}` | Botón de acceso a las listas de preparación (xlsx). — obligatoria: se reinserta automáticamente si falta | Acceder a las listas de preparación: {{ exports_link }}. |
| `{{ reminder_link }}` | Enlace para activar un recordatorio, si la función está activa. — obligatoria: se reinserta automáticamente si falta | "¿Necesita un recordatorio? {{ reminder_link }}". |
| `{{ permanence_board_reminder }}` | Recordatorio de tareas/permanencias en las que el socio está inscrito. — obligatoria: se reinserta automáticamente si falta | Mostrar automáticamente "Está inscrito en la recepción". |
| `{{ signature }}` | Firma del equipo/coordinador configurada. — obligatoria: se reinserta automáticamente si falta | Terminar el correo con {{ signature }}. |

*Etiquetas obligatorias: `{{ exports_link }}`, `{{ reminder_link }}`, `{{ permanence_board_reminder }}`, `{{ signature }}`.*

#### Correo de pedido / anulación de pedido al socio

| Balise | Ce qu'elle affiche | Exemple d'usage |
| --- | --- | --- |
| `{{ name }}` | Nombre del socio / nombre largo de cesta. | "Hola {{ name }}," |
| `{{ basket_name }}` | Nombre corto de cesta. | "Su cesta {{ basket_name }} está registrada." |
| `{{ permanence_link }}` | Enlace a la permanencia correspondiente. | "Su pedido para {{ permanence_link }}." |
| `{{ last_balance_link }}` | Enlace al histórico/saldo del socio. | "Ver detalle: {{ last_balance_link }}." |
| `{{ order_amount }}` | Importe del pedido. | "Importe del pedido: {{ order_amount }}." |
| `{{ delivery_point }}` | Punto de entrega, si se usa. | "Recogida: {{ delivery_point }}." |
| `{{ signature }}` | Firma del equipo. — obligatoria: se reinserta automáticamente si falta | Terminar el correo con {{ signature }}. |

*Etiquetas obligatorias: `{{ signature }}`.*

#### Correo al productor

| Balise | Ce qu'elle affiche | Exemple d'usage |
| --- | --- | --- |
| `{{ name }}` | Nombre del productor. | "Hola {{ name }}," |
| `{{ permanence }}` | Nombre de la permanencia. | "Para {{ permanence }}..." |
| `{{ permanence_link }}` | Enlace clicable a la permanencia. | "Pedido para {{ permanence_link }}." |
| `{{ order_empty }}` | Verdadero si no hay pedido para este productor. | Condición: mostrar "Sin pedido esta semana" si está vacío. |
| `{{ duplicate }}` | Verdadero si el pedido se proporciona por duplicado. | Condición: avisar de que se adjunta un duplicado. |
| `{{ order_download_link }}` | Botón para descargar la hoja de pedido del productor (xlsx). — obligatoria: se reinserta automáticamente si falta | Descargar su hoja de pedido: {{ order_download_link }}. |
| `{{ signature }}` | Firma del equipo. — obligatoria: se reinserta automáticamente si falta | Terminar el correo con {{ signature }}. |

*Etiquetas obligatorias: `{{ order_download_link }}`, `{{ signature }}`.*

#### Correo al equipo de preparación

| Balise | Ce qu'elle affiche | Exemple d'usage |
| --- | --- | --- |
| `{{ permanence_link }}` | Enlace a la permanencia correspondiente. | "Preparación para {{ permanence_link }}." |
| `{{ board_composition }}` | Composición del equipo inscrito. | "Equipo: {{ board_composition }}." |
| `{{ permanence_board_reminder }}` | Recordatorio de tareas/permanencias en las que el socio está inscrito. — obligatoria: se reinserta automáticamente si falta | Mostrar automáticamente "Está inscrito en la recepción". |
| `{{ signature }}` | Firma del equipo. — obligatoria: se reinserta automáticamente si falta | Terminar el correo con {{ signature }}. |

*Etiquetas obligatorias: `{{ permanence_board_reminder }}`, `{{ signature }}`.*

**Alias obsoletos**: `{{ long_basket_name }}` → `{{ name }}`, `{{ short_basket_name }}` → `{{ basket_name }}`, `{{ board_composition_and_description }}` → `{{ board_composition }}`, `{{ long_profile_name }}` → `{{ name }}`. siguen funcionando y se reescriben a la etiqueta canónica en el envío

**Etiquetas eliminadas**: `{{ last_balance }}`, `{{ on_hold_movement }}`, `{{ payment_needed }}`. aún se aceptan en las plantillas existentes pero se renderizan vacías; se muestra una advertencia en la vista previa de administración
<!-- email-tag-docs:end -->

> **Buen reflejo:** después de modificar una plantilla de correo, pruebe con un grupo pequeño o una permanencia de prueba antes de un envío real.

## Encuestas / decisiones

Menú: **Gestionar > Encuestas / Decisiones** (si está activado). Esta herramienta permite consultar a los socios o conservar una traza formal de una decisión colectiva.

### ¿Para qué sirve?

- **Encuesta:** recoger la opinión de los socios antes de elegir.
- **Decisión:** documentar una elección validada por el grupo.

### Ejemplos

| Necesidad | Uso | Resultado esperado |
| --- | --- | --- |
| Elegir una nueva franja horaria de distribución | Crear una encuesta con varias opciones horarias. | Ver rápidamente la opción preferida. |
| Validar un nuevo productor | Crear una encuesta o decisión según su gobernanza. | Conservar una traza clara de la opinión o elección del grupo. |
| Decidir una cuota excepcional | Documentar la decisión y sus modalidades. | Los coordinadores saben qué se decidió y cuándo. |

## Consejos y buenas prácticas

- **Antes de abrir:** comprobar productores, productos, precios, stock, fechas, puntos de entrega y texto de los correos.
- **Durante el pedido:** evitar grandes cambios estructurales; preferir un ajuste en caja o un imprevisto.
- **Antes de facturar:** comprobar no entregados, envases, cuotas, imprevistos y totales.
- **Trazabilidad:** usar "No entregado" o "No devuelto" en lugar de eliminar una línea; conserva el histórico de lo que se pidió.
- **Comunicación:** probar las plantillas de correo y consultar el registro de correos en caso de duda.
- **Exportaciones:** usarlas como herramienta de control antes de facturar, no solo después.

> **¿Necesita ayuda?** Busque ayuda entre otros miembros de su grupo y haga recomendaciones de mejora a Patrick Colmant ([<pcolmant@repanier.be>](mailto:<pcolmant@repanier.be>)).
