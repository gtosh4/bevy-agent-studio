# The Bevy 0.20.1 remote-protocol surface

Fact sheet for `bevy_remote-0.20.1`, read out of the vendored crate sources on 2026-12-24.
Every claim cites `file:line`. Citation roots:

- `R/` = `~/.cargo/registry/src/index.crates.io-1949cf8c6b5b557f/`
- crate paths are given in full under `R/`, e.g. `R/bevy_remote-0.20.1/src/lib.rs:572`.

Anything not verified in the sources is flagged **[UNVERIFIED]**.

---

## 0. Corrections to the working assumptions

These contradict what the brief assumed. They matter more than anything else here.

1. **The method names are not `bevy/query` / `bevy/get`.** In 0.20.1 every built-in method is
   dotted and namespaced: `world.query`, `world.get_components`, `registry.schema`,
   `rpc.discover`, `schedule.list`. The `bevy/*` spelling is pre-0.16 and is gone — there is no
   alias. See the constants at `R/bevy_remote-0.20.1/src/builtin_methods.rs:45-111` and §2.

2. **`RemotePlugin::with_method` is private.** The crate-level doc example at
   `R/bevy_remote-0.20.1/src/lib.rs:504` writes `.with_method("super_user/cool_method", handler)`,
   but that function is declared without `pub` at `R/bevy_remote-0.20.1/src/lib.rs:611`
   (`fn with_method<M>(…, to_main: bool)`). The doc block is marked ```ignore so it is never
   compile-checked. The public entry points are `with_method_main` / `with_method_render` and
   `with_watching_method_main` / `with_watching_method_render` (lib.rs:591, 601, 632, 642). Use
   those. See §3.

3. **Input-as-messages is not just good practice, it is a first-class built-in.**
   `world.write_message` (`builtin_methods.rs:96`) deserialises a reflected `Message` and writes
   it into the world's message queue (`builtin_methods.rs:1519-1551`). Bevy's own
   `examples/remote/integration_test.rs` clicks a UI button over BRP by writing
   `bevy_window::WindowEvent::{CursorMoved, MouseButtonInput}` messages — no resource writes
   anywhere. See §2 and §7.

4. **Type registration is largely automatic in 0.20.** `bevy`'s default feature set turns on
   `reflect_auto_register`, and `App::default()` then builds the registry with
   `AppTypeRegistry::new_with_derived_types()` (`R/bevy_app-0.20.1/src/app.rs:119`), which calls
   `TypeRegistry::register_derived_types()` (`R/bevy_ecs-0.20.1/src/reflect/mod.rs:61`,
   `R/bevy_reflect-0.20.1/src/type_registry.rs:161`). Every type that derives `Reflect` is
   collected via `inventory` and registered without an `app.register_type::<T>()` call. Generic
   monomorphisations are the documented exception and still need manual registration
   (`R/bevy_reflect-0.20.1/src/lib.rs:531-533`). See §4.

5. **A screenshot does not need a custom method.** `Screenshot` is a reflected `Component` and
   `ScreenshotCaptured` a reflected `EntityEvent`, so the whole capture can be driven by
   `world.spawn_entity` + `world.observe+watch`, with the image arriving as JSON. See §7.

6. **Requests are processed in `RemoteLast`, a schedule inserted after `Last`** — not in
   `Update`, and not off-schedule. See §5.

---

## 1. Plugins and wiring

### `RemotePlugin` — the protocol core, no transport

`R/bevy_remote-0.20.1/src/lib.rs:572`

```rust
pub struct RemotePlugin {
    /// The verbs that the server will recognize and respond to for the main app.
    methods: RwLock<Vec<(String, RemoteMethodHandler)>>,
    /// The verbs that the server will recognize and respond to for the render subapp.
    render_methods: RwLock<Vec<(String, RemoteMethodHandler)>>,
}
```

Both fields are private; the type is built only through `Default` plus the `with_*` builders.
There is **no public constructor for an empty plugin** — `fn empty()` at lib.rs:582 is private,
and `fn add_default_methods` at lib.rs:672 likewise.

`Default` (lib.rs:791-803) registers all built-in methods on the main app, and, when the
`bevy_render` feature is on (it is by default), registers the same set again on the render
sub-app:

```rust
impl Default for RemotePlugin {
    fn default() -> Self {
        let mut t = Self::empty();
        t = t.add_default_methods(true);
        #[cfg(feature = "bevy_render")]
        { t = t.add_default_methods(false); }
        t
    }
}
```

`RemotePlugin` carries **no address or port** — it is transport-agnostic. Its `build`
(lib.rs:805-900) registers each handler as a boxed one-shot system
(`world.register_boxed_system`), inserts `RemoteMethods`, `SchemaTypesMetadata`,
`RemoteWatchingRequests`, `BrpEventObservers`, adds `setup_mailbox_channel` to `PreStartup`, and
wires the `RemoteLast` schedule (§5).

### `RemoteHttpPlugin` — the HTTP/JSON-RPC transport

`R/bevy_remote-0.20.1/src/http.rs:113`, gated `#![cfg(not(target_family = "wasm"))]` (http.rs:11)
and behind the crate's `http` feature (default-on).

```rust
pub struct RemoteHttpPlugin {
    address: IpAddr,
    port: u16,
    render_port: u16,
    headers: Headers,
}
```

Defaults (http.rs:124-133) come from the constants:

| constant | value | cite |
|---|---|---|
| `DEFAULT_ADDR` | `IpAddr::V4(127.0.0.1)` | http.rs:60 |
| `DEFAULT_PORT` | `15702` | http.rs:52 |
| `DEFAULT_RENDER_PORT` | `15703` | http.rs:57 |

Builder methods, all `#[must_use]`:

- `pub fn with_address(mut self, address: impl Into<IpAddr>) -> Self` (http.rs:167)
- `pub fn with_port(mut self, port: u16) -> Self` (http.rs:173)
- `pub fn with_headers(mut self, headers: Headers) -> Self` (http.rs:199)
- `pub fn with_header(mut self, name: impl TryInto<HeaderName>, value: impl TryInto<HeaderValue>) -> Self` (http.rs:205)

**Caveat: there is no `with_render_port`.** `with_port` sets only `port`; the render sub-app port
stays `DEFAULT_RENDER_PORT = 15703` unless you construct the struct another way, which you cannot,
because the fields are private. Two apps on one machine with `bevy_render` enabled will therefore
collide on 15703 even if you give each a distinct main port. (Grep over `http.rs` for
`render_port` shows assignments only in `Default::default` at http.rs:129 and the plugin `build`
at http.rs:149.)

`Headers` (http.rs:68) is a `HashMap<HeaderName, HeaderValue>` with `new()` and a chainable
`insert(name, value)` that **panics on an invalid header name or value** (http.rs:84-89).

The plugin inserts `HostAddress(pub IpAddr)` (http.rs:220) and `HostPort(pub u16)` (http.rs:227)
as resources and adds `start_http_server` to `Startup` (http.rs:136-139). Changing those resources
at runtime has no effect — documented at http.rs:216-219 and http.rs:223-226.

### Exact `App` wiring

Verbatim from `R/bevy-0.20.1/examples/remote/server.rs:16-23`:

```rust
App::new()
    .add_plugins(DefaultPlugins)
    .add_plugins(RemotePlugin::default())
    .add_plugins(RemoteHttpPlugin::default())
    .add_systems(Startup, setup)
    .add_systems(Update, remove.run_if(input_just_pressed(KeyCode::Space)))
    .add_systems(Update, move_cube)
    .run();
```

with imports from `R/bevy-0.20.1/examples/remote/server.rs:7-11`:

```rust
use bevy::{
    input::common_conditions::input_just_pressed,
    prelude::*,
    remote::{http::RemoteHttpPlugin, RemotePlugin},
};
```

`R/bevy-0.20.1/examples/remote/app_under_test.rs:28-32` shows the identical pair of
`add_plugins` calls. Both examples declare `required-features = ["bevy_remote"]`
(`R/bevy-0.20.1/Cargo.toml:3426`, `:4809`).

Clients POST to the root URL: `format!("http://{DEFAULT_ADDR}:{DEFAULT_PORT}/")`
(`R/bevy-0.20.1/examples/remote/integration_test.rs:31`).

---

## 2. The built-in method list

The constants are `R/bevy_remote-0.20.1/src/builtin_methods.rs:45-111`; the wiring that binds each
name to its handler is `R/bevy_remote-0.20.1/src/lib.rs:678-785`. **23 methods**, of which 3 are
`+watch` streams.

| method string | const (builtin_methods.rs) | handler fn | mutates | params | result |
|---|---|---|---|---|---|
| `world.get_components` | `BRP_GET_COMPONENTS_METHOD`:45 | `process_remote_get_components_request`:598 (`&World`) | no | `{entity, components[], strict?}` → `BrpGetComponentsParams`:118 | lenient `{components{}, errors{}}` or strict `{type: value}` — `BrpGetComponentsResponse`:469 |
| `world.query` | `BRP_QUERY_METHOD`:48 | `process_remote_query_request`:857 (`&mut World`) | no | `{data:{components[],option,has[]}, filter:{with[],without[]}, strict?}` — `BrpQueryParams`:152, `BrpQuery`:383, `BrpQueryFilter`:409 | `Vec<BrpQueryRow>` = `[{entity, components{}, has{}}]`:564 |
| `world.spawn_entity` | `BRP_SPAWN_ENTITY_METHOD`:51 | `process_remote_spawn_entity_request`:1058 | **yes** | `{components: {type: value}}`:172 | `{entity}` — `BrpSpawnEntityResponse`:461 |
| `world.despawn_entity` | `BRP_DESPAWN_COMPONENTS_METHOD`:60 (the const name is a misnomer; the string is `world.despawn_entity`) | `process_remote_despawn_entity_request`:1335 | **yes** | `{entity}`:189 | `null` |
| `world.insert_components` | `BRP_INSERT_COMPONENTS_METHOD`:54 | `process_remote_insert_components_request`:1117 | **yes** | `{entity, components{}}`:226 | `null` |
| `world.remove_components` | `BRP_REMOVE_COMPONENTS_METHOD`:57 | `process_remote_remove_components_request`:1284 | **yes** | `{entity, components[]}`:198 | `null` |
| `world.mutate_components` | `BRP_MUTATE_COMPONENTS_METHOD`:69 | `process_remote_mutate_components_request`:1168 | **yes** | `{entity, component, path, value}`:286 | `null` |
| `world.reparent_entities` | `BRP_REPARENT_ENTITIES_METHOD`:63 | `process_remote_reparent_entities_request`:1347 | **yes** | `{entities[], parent?}`:259 | `null` |
| `world.list_components` | `BRP_LIST_COMPONENTS_METHOD`:66 | `process_remote_list_components_request`:1378 | no | optional `{entity}`:277 | sorted `Vec<String>`:515 |
| `world.get_resources` | `BRP_GET_RESOURCE_METHOD`:78 | `process_remote_get_resources_request`:618 | no | `{resource}`:140 | `{value}` — `BrpGetResourcesResponse`:484 |
| `world.insert_resources` | `BRP_INSERT_RESOURCE_METHOD`:81 | `process_remote_insert_resources_request`:1136 | **yes** | `{resource, value}`:245 | `null` |
| `world.remove_resources` | `BRP_REMOVE_RESOURCE_METHOD`:84 | `process_remote_remove_resources_request`:1313 | **yes** | `{resource}`:215 | `null` |
| `world.mutate_resources` | `BRP_MUTATE_RESOURCE_METHOD`:87 | `process_remote_mutate_resources_request`:1229 | **yes** | `{resource, path, value}`:308 | `null` |
| `world.list_resources` | `BRP_LIST_RESOURCES_METHOD`:90 | `process_remote_list_resources_request`:1414 | no | none | sorted `Vec<String>`:518 |
| `world.trigger_event` | `BRP_TRIGGER_EVENT_METHOD`:93 | `process_remote_trigger_event_request`:1481 | **yes** | `{event, value?}`:327 | `null` |
| `world.write_message` | `BRP_WRITE_MESSAGE_METHOD`:96 | `process_remote_write_message_request`:1519 | **yes** | `{message, value?}`:340 | `null` |
| `world.get_components+watch` | `BRP_GET_COMPONENTS_AND_WATCH_METHOD`:72 | `process_remote_get_components_watching_request`:662 | no | same as `world.get_components` | `{components{}, removed[], errors{}}` — `BrpGetComponentsWatchingResponse`:492 |
| `world.list_components+watch` | `BRP_LIST_COMPONENTS_AND_WATCH_METHOD`:75 | `process_remote_list_components_watching_request`:1435 | no | `{entity}` (required) | `{added[], removed[]}` — `BrpListComponentsWatchingResponse`:522 |
| `world.observe+watch` | `BRP_OBSERVE_METHOD`:105 | `process_remote_observe_watching_request`:1570 | **yes** — it spawns an observer entity (builtin_methods.rs:1655-1659) | `{event, entity?}` — `BrpObserveParams`:357 | array of serialised events |
| `registry.schema` | `BRP_REGISTRY_SCHEMA_METHOD`:99 | `export_registry_types`:1668 (`&World`) | no | optional `{with_crates[], without_crates[], type_limit:{with[],without[]}}` — `BrpJsonSchemaQueryFilter`:428, `JsonSchemaTypeLimit`:447 | `{type_path: JsonSchemaBevyType}` |
| `schedule.list` | `BRP_SCHEDULE_LIST`:102 | `schedule_list`:1722 (`&World`) | no | none | `{schedule_labels[], unavailable_schedule_labels[], empty_schedule_labels[]}` — `BrpScheduleListResponse`:537 |
| `schedule.graph` | `BRP_SCHEDULE_GRAPH`:108 | `schedule_graph`:1748 (`&mut World`) | initialises the schedule if dirty (builtin_methods.rs:1765) | `{schedule_label}` — private `BrpScheduleGraphParams`, builtin_methods.rs:352-356 | `{schedule_data}` — `BrpScheduleGraphResponse`:557 |
| `rpc.discover` | `RPC_DISCOVER_METHOD`:111 | `process_remote_list_methods_request`:1079 | no | none | OpenRPC 1.3.2 document with `servers[0].url = "{addr}:{port}"` (builtin_methods.rs:1086-1113) |

Notes read from the handlers:

- **`world.query` with `option: "all"`.** `ComponentSelector` (builtin_methods.rs:842) is
  `All | Paths(Vec<String>)` with `#[serde(rename_all = "snake_case")]` and `Paths` untagged, so
  the JSON is either the string `"all"` or an array of type paths. Default is `Paths(vec![])`
  (builtin_methods.rs:851-855).
- **`world.query` with no params at all** is accepted and treated as an empty query
  (builtin_methods.rs:866-873).
- **`world.list_components` without params** lists every registered type that carries
  `ReflectComponent` (builtin_methods.rs:1399-1404); **with** `{entity}` it walks the entity's
  archetype and returns `ComponentInfo::name()`, which includes components that are *not*
  reflected (builtin_methods.rs:1388-1396). The two forms return different name universes.
- **`world.get_resources` requires both `ReflectResource` and `ReflectComponent`**
  (builtin_methods.rs:628-631) — see §4, it is satisfied automatically.
- Resource values are unwrapped from the single-key `ReflectSerializer` map before being returned
  (builtin_methods.rs:640-657).
- `rpc.discover` enumerates `RemoteMethods` and therefore lists custom methods too
  (builtin_methods.rs:1083, lib.rs:984-987).

### Entity encoding

`Entity` serialises as a single `u64`: `serializer.serialize_u64(self.to_bits())`
(`R/bevy_ecs-0.20.1/src/entity/mod.rs:633-638`), where
`to_bits = index as u64 | ((generation as u64) << 32)` (entity/mod.rs:566-567). Hence the
`4294967298` in the crate docs (`R/bevy_remote-0.20.1/src/lib.rs:17`).

---

## 3. Registering a custom method

### The signatures, verbatim

`R/bevy_remote-0.20.1/src/lib.rs:589-599`:

```rust
    /// Add a remote method to the plugin using the given `name` and `handler` to main app.
    #[inline]
    pub fn with_method_main<M>(
        self,
        name: impl Into<String>,
        handler: impl IntoSystem<In<Option<Value>>, BrpResult, M>,
    ) -> Self {
        self.with_method(name, handler, true)
    }
```

`R/bevy_remote-0.20.1/src/lib.rs:630-640`:

```rust
    /// Add a remote method with a watching handler to the plugin using the given `name` to main app.
    #[inline]
    pub fn with_watching_method_main<M>(
        self,
        name: impl Into<String>,
        handler: impl IntoSystem<In<Option<Value>>, BrpResult<Option<Value>>, M>,
    ) -> Self {
        self.with_watching_method(name, handler, true)
    }
```

`with_method_render` (lib.rs:601) and `with_watching_method_render` (lib.rs:642) are the same with
`to_main = false`; they register into the `RenderApp` sub-app (lib.rs:852-872) and are only
reachable on the render port.

The handler is **a system**, not a closure-with-`&mut World`: the bound is
`IntoSystem<In<Option<Value>>, BrpResult, M>`, and `with_method` converts it immediately with
`IntoSystem::into_system(handler)` (lib.rs:611-628; the watching equivalent at lib.rs:652-669).
Any system params work alongside the `In`.

The shape the crate documents (`R/bevy_remote-0.20.1/src/lib.rs:512-518`, this block *is*
compile-tested):

```rust
fn handler(In(params): In<Option<Value>>, world: &mut World) -> BrpResult {
    todo!()
}
```

and lib.rs:520-521: *"Arbitrary system parameters can be used in conjunction with the optional
`Value` input. The handler system will always run with exclusive `World` access."* The built-ins
show the range in practice: `&World` (builtin_methods.rs:598), `&mut World`
(builtin_methods.rs:857), and `&World` plus `Local<…>` (builtin_methods.rs:662-666).

Return types:

```rust
pub type BrpResult<T = Value> = Result<T, BrpError>;              // lib.rs:1428
pub type RemoteInstantMethodSystemId  = SystemId<In<Option<Value>>, BrpResult>;                 // lib.rs:940
pub type RemoteWatchingMethodSystemId = SystemId<In<Option<Value>>, BrpResult<Option<Value>>>;  // lib.rs:950
```

An instant handler returns `Ok(Value)` or `Err(BrpError)`. A watching handler returns
`Ok(None)` when nothing changed — that frame produces no SSE frame (lib.rs:1533-1537).

### Wiring a custom method

```rust
App::new()
    .add_plugins(DefaultPlugins)
    .add_plugins(
        RemotePlugin::default()
            .with_method_main("studio.snapshot", snapshot_handler),
    )
    .add_plugins(RemoteHttpPlugin::default())
    .run();
```

(built from the public signature at lib.rs:591 and the `add_plugins` pattern at
`R/bevy-0.20.1/examples/remote/server.rs:18-20`; the upstream doc example at lib.rs:504 uses the
private `with_method` and will not compile as written.)

### Deserialising params

Two public helpers, `R/bevy_remote-0.20.1/src/builtin_methods.rs:576-594`:

```rust
pub fn parse<T: for<'de> Deserialize<'de>>(value: Value) -> Result<T, BrpError> {
    serde_json::from_value(value).map_err(|err| BrpError {
        code: error_codes::INVALID_PARAMS,
        message: err.to_string(),
        data: None,
    })
}

pub fn parse_some<T: for<'de> Deserialize<'de>>(value: Option<Value>) -> Result<T, BrpError>
```

`parse_some(None)` yields `INVALID_PARAMS` with `"Params not provided"` (builtin_methods.rs:586-594).
For an optional-params method, match on `params` directly, as `export_registry_types` does
(builtin_methods.rs:1669-1672).

### Returning errors

Construct `BrpError` directly (`lib.rs:1304-1312`) or use the constructors at lib.rs:1314-1385:
`entity_not_found(Entity)`, `component_not_present(&str, Entity)`, `component_error<E: ToString>`,
`resource_not_present(&str)`, `resource_error<E: ToString>`, `internal<E: ToString>`,
`self_reparent(Entity)`. Each sets the matching code from `error_codes` (§5).

### Runtime registration

`RemoteMethods` is a public `Resource` (lib.rs:965) with
`insert(&mut self, method_name: impl Into<String>, handler: RemoteMethodSystemId) -> Option<RemoteMethodSystemId>`
(lib.rs:976-982), `get(&self, method: &str)` (lib.rs:985) and `methods(&self) -> Vec<String>`
(lib.rs:990). To add a method after startup you must first obtain a `SystemId` yourself (the
plugin path uses `world.register_boxed_system`, lib.rs:816) and wrap it in
`RemoteMethodSystemId::{Instant, Watching}` (lib.rs:955-961).

---

## 4. Reflection requirements

### What a component needs

Read from `deserialize_components` / `get_reflect_component` /
`get_component_type_registration` (builtin_methods.rs:1908-1981):

1. `#[derive(Component, Reflect)]`.
2. `#[reflect(Component)]` — this is what puts `ReflectComponent` type data in the registration.
   Without it, reads fail with ``"Component `{}` isn't reflectable"`` (builtin_methods.rs:1968,
   also :1900).
3. Presence in the `AppTypeRegistry` — in 0.20 this is automatic (§0.4). Without it,
   ``"Unknown component type: `{}`"`` (builtin_methods.rs:1979, :1916).

`R/bevy-0.20.1/examples/remote/server.rs:87-89` shows the full shape used upstream:

```rust
#[derive(Component, Reflect, Serialize, Deserialize)]
#[reflect(Component, Serialize, Deserialize)]
struct Cube(f32);
```

`#[reflect(Serialize, Deserialize)]` is **not** required for BRP to work — the crate serialises
through `ReflectSerializer` (builtin_methods.rs:816, :1041) and deserialises through
`TypedReflectDeserializer` (builtin_methods.rs:1918-1921), both of which walk the reflected
structure field by field. Adding it makes the type use its own serde impl instead and changes the
wire shape. It also surfaces in `registry.schema` output as the strings `"Serialize"` /
`"Deserialize"` in `reflectTypes` (`R/bevy_remote-0.20.1/src/schemas/mod.rs:37-38`).

### What a resource needs

`pub trait Resource: Component {}` (`R/bevy_ecs-0.20.1/src/resource.rs:87`) — resources are
components in 0.20. And `#[reflect(Resource)]` pulls `ReflectComponent` in automatically:

```rust
impl<R: Resource + FromReflect + TypePath> CreateTypeData<R> for ReflectResource {
    fn create_type_data(_input: ()) -> Self { ReflectResource }
    fn insert_dependencies(type_registration: &mut TypeRegistration) {
        type_registration.register_type_data::<ReflectComponent, R>();
    }
}
```
(`R/bevy_ecs-0.20.1/src/reflect/resource.rs:33-41`) — so `world.get_resources`' double requirement
(§2) is satisfied by `#[reflect(Resource)]` alone. Upstream shape
(`R/bevy-0.20.1/examples/remote/server.rs:67-75`):

```rust
#[derive(Resource, Reflect, Serialize, Deserialize)]
#[reflect(Resource, Serialize, Deserialize)]
pub struct TestResource { pub foo: Vec2, pub bar: bool }
```

### What an event / message needs

- `world.trigger_event` needs `ReflectEvent`, from `#[reflect(Event)]`
  (`R/bevy_ecs-0.20.1/src/reflect/event.rs:33`, :125). Missing ⇒ ``"Event `{event}` is not
  reflectable"`` with `RESOURCE_ERROR` (builtin_methods.rs:1497-1501).
- `world.write_message` needs `ReflectMessage`, from `#[reflect(Message)]`
  (`R/bevy_ecs-0.20.1/src/reflect/message.rs:26`, :100). Missing ⇒ ``"Message `{message}` is not
  reflectable"`` (builtin_methods.rs:1534-1538). `bevy_window::WindowEvent` has it
  (`R/bevy_window-0.20.1/src/event.rs:493-504`, `reflect(Debug, PartialEq, Clone, Message)`), and
  `WindowPlugin` registers the message queue with `add_message::<WindowEvent>()`
  (`R/bevy_window-0.20.1/src/lib.rs:107`).
- `world.observe+watch` also needs `ReflectEvent`; it builds the observer via
  `reflect_event.create_observer(callback)` and spawns it, optionally scoped with
  `.with_entity(target)` (builtin_methods.rs:1653-1659).

### Errors for unregistered / unreflectable types

| situation | message | code |
|---|---|---|
| type path not in registry | ``Unknown component type: `{}` `` (builtin_methods.rs:1979, :1916) | `COMPONENT_ERROR` -23402 |
| registered but no `ReflectComponent` | ``Component `{}` isn't reflectable`` (builtin_methods.rs:1968, :1900) | `COMPONENT_ERROR` |
| query, `strict: true`, type absent from world | ``Component `{}` isn't registered or used in the world`` (builtin_methods.rs:1845-1848) | `COMPONENT_ERROR` |
| query, `strict: false`, type absent | silently dropped into `unregistered_components`; `has` reports `false` (builtin_methods.rs:1849-1851, :1875-1877) | — |
| mutate, type unknown | ``Unknown component type: `{}` `` (builtin_methods.rs:1185) | `COMPONENT_ERROR` |
| mutate, no `ComponentId` in world | ``Component `{}` isn't registered`` (builtin_methods.rs:1192) | `COMPONENT_ERROR` |
| mutate, no `ReflectComponent` | ``Cannot reflect component `{}` `` (builtin_methods.rs:1196) | `COMPONENT_ERROR` |
| field path type unknown | ``Unknown component field type: `{}` `` (builtin_methods.rs:1209) | `COMPONENT_ERROR` |
| insert with unregistered types | ``Unregistered component types: {:?}`` (builtin_methods.rs:1298) | `COMPONENT_ERROR` |
| resource path not in registry | ``Unknown resource type: `{}` `` (builtin_methods.rs:2003, :1936) | `RESOURCE_ERROR` -23501 |
| registered but no `ReflectResource` | ``Resource `{}` isn't reflectable`` (builtin_methods.rs:1992) | `RESOURCE_ERROR` |
| deserialisation failure | ``{path} is invalid: {err}`` (builtin_methods.rs:1921, :1941) | `COMPONENT_ERROR` / `RESOURCE_ERROR` |

Note `strict: false` is the default on both `world.get_components` and `world.query`
(`#[serde(default)]` on the `strict` fields of `BrpGetComponentsParams`:118 and
`BrpQueryParams`:152), so unreadable components silently
vanish from results unless you ask for strict mode.

### What the protocol gives you for schema

`registry.schema` returns a `HashMap<String, JsonSchemaBevyType>`
(builtin_methods.rs:1717). `JsonSchemaBevyType` is `#[serde(rename_all = "camelCase")]`
(`R/bevy_remote-0.20.1/src/schemas/json_schema.rs:222-224`) with fields:
`shortPath`, `typePath`, `modulePath?`, `crateName?`, `reflectTypes[]`, `kind`, `keyType?`,
`valueType?`, `type`, `additionalProperties?`, `componentInfo?`, `properties{}`, `required[]`,
`oneOf[]`, `prefixItems[]`, `items?` (json_schema.rs:226-291). `componentInfo` carries `mutable`,
`storageType`, `isSendAndSync`, `requiredComponentTypes[]`, `relationshipKind?`
(json_schema.rs:356-366).

`reflectTypes` entries are the strings mapped in `SchemaTypesMetadata::default`
(`R/bevy_remote-0.20.1/src/schemas/mod.rs:30-39`): `"Component"`, `"Resource"`, `"Event"`,
`"Default"`, `"Asset"`, `"AssetHandle"` (last two under the `bevy_asset` feature), `"Serialize"`,
`"Deserialize"`. `SchemaTypesMetadata::map_type_data::<T>(name)` (schemas/mod.rs:45) lets an
application add its own marker names.

So: the protocol **does** ship a generated schema endpoint. What it does not ship is anything that
tells a client which components are semantically meaningful.

---

## 5. Error model and transport

### Error codes

`R/bevy_remote-0.20.1/src/lib.rs:1387-1426`, all `i16`:

| constant | value | produced when |
|---|---|---|
| `PARSE_ERROR` | `-32700` | defined but **never constructed anywhere in the crate** — grep for `PARSE_ERROR` finds only lib.rs:1392. Malformed JSON surfaces as `INVALID_REQUEST` instead (http.rs:345-352). |
| `INVALID_REQUEST` | `-32600` | body is not a valid `BrpBatch` (http.rs:344-352); a single request fails `BrpRequest` deserialisation (http.rs:392-402); a `+watch` method appears inside a batch (http.rs:328-336) |
| `METHOD_NOT_FOUND` | `-32601` | no handler for the name — `"Method `{}` not found"` (lib.rs:1489-1493) |
| `INVALID_PARAMS` | `-32602` | `parse` / `parse_some` failure (builtin_methods.rs:576-594) |
| `INTERNAL_ERROR` | `-32603` | `world.run_system_with` fails: `"Failed to run method handler: {error}"` (lib.rs:1500-1506, :1553-1559); `BrpError::internal` (lib.rs:1370) |
| `ENTITY_NOT_FOUND` | `-23401` | `BrpError::entity_not_found` → `"Entity {entity} not found"` (lib.rs:1316-1322) |
| `COMPONENT_ERROR` | `-23402` | `BrpError::component_error` (lib.rs:1336) |
| `COMPONENT_NOT_PRESENT` | `-23403` | `"Component `{c}` not present in Entity {e}"` (lib.rs:1326-1332) |
| `SELF_REPARENT` | `-23404` | `"Cannot reparent Entity {entity} to itself"` (lib.rs:1378-1384) |
| `RESOURCE_ERROR` | `-23501` | `BrpError::resource_error` (lib.rs:1360) — also used for unknown event/message types (builtin_methods.rs:1491, :1530) |
| `RESOURCE_NOT_PRESENT` | `-23502` | `"Resource `{r}` not present in the world"` (lib.rs:1350-1356) |

`BrpError` (lib.rs:1304-1312): `{ code: i16, message: String, data: Option<Value> }` with
`data` skipped when `None`. No built-in constructor ever sets `data`.

### Envelopes

Request, `R/bevy_remote-0.20.1/src/lib.rs:1040-1052`:

```rust
pub struct BrpRequest {
    pub method: String,
    pub id: Option<Value>,
    pub params: Option<Value>,
}
```

Serialisation always emits `"jsonrpc":"2.0"` and omits `id`/`params` when `None`
(lib.rs:1058-1073); deserialisation **rejects** any `jsonrpc` value other than `"2.0"` and
requires the field to be present (lib.rs:1097-1112). `method` is required; `id` and `params` are
optional (tests at lib.rs:1596-1625).

Response: `BrpResponse { id: Option<Value>, payload: BrpPayload }` (lib.rs:1161) serialised as
`{"jsonrpc":"2.0","id":…,"result":…}` or `…,"error":…` (lib.rs:1176-1190);
`BrpPayload` is `Result(Value) | Error(BrpError)` (lib.rs:1286-1292). `BrpResponse::new(id, BrpResult)`
at lib.rs:1277-1283.

Batches: `BrpBatch` is `#[serde(untagged)] { Batch(Vec<Value>), Single(Value) }` (lib.rs:1435-1440);
a batch responds with a JSON array (http.rs:321-342). The `id` is scraped out of the raw object
before parsing so it can be echoed even on a parse failure (http.rs:389).

### HTTP specifics

- Any HTTP method is accepted; only the body is read (http.rs:371-372). Examples use `POST` to `/`.
- Non-streaming responses: `Content-Type: application/json` (http.rs:364-368).
- `+watch` responses: `Content-Type: text/event-stream` (http.rs:371-376), framed as
  `format!("data: {serialized}\n\n")` (http.rs:450-451). Detection is literally
  `request.method.contains("+watch")` (http.rs:405) — a custom method whose name contains
  `+watch` is treated as a stream regardless of how it was registered.
- The response channel is bounded: 8 slots for a watch, 1 otherwise (http.rs:406-407).
- Configured `Headers` are appended to every response (http.rs:378-380).

### Scheduling — what matters for frame-stepping

`RemotePlugin::build`, lib.rs:829-849:

```rust
app.init_schedule(RemoteLast)
    .world_mut()
    .resource_mut::<MainScheduleOrder>()
    .insert_after(Last, RemoteLast);
…
    .configure_sets(RemoteLast, (RemoteSystems::ProcessRequests, RemoteSystems::Cleanup).chain())
    .add_systems(
        RemoteLast,
        (
            (process_remote_requests, process_ongoing_watching_requests)
                .chain()
                .in_set(RemoteSystems::ProcessRequests),
            remove_closed_watching_requests.in_set(RemoteSystems::Cleanup),
        ),
    );
```

- `RemoteLast` is a public `ScheduleLabel` (lib.rs:911) and runs **after `Last`**, i.e. at the very
  end of each `Main` run. `RemoteSystems::{ProcessRequests, Cleanup}` (lib.rs:917-922) are public
  for ordering.
- `process_remote_requests` is an exclusive system (`&mut World`, lib.rs:1482) that drains the
  mailbox with `try_recv` in a loop (lib.rs:1486).
- The mailbox is `async_channel::bounded(CHANNEL_SIZE)` with `CHANNEL_SIZE = 16`
  (lib.rs:564, :1472). The HTTP task **awaits** `request_sender.send(...)` (http.rs:409-415), so a
  17th in-flight request blocks its IO task rather than being dropped — but if the app is not
  stepping, nothing drains, and clients just wait.
- **One request per method per frame is not guaranteed and one failure stops the frame's drain.**
  On an unknown method the loop does `return`, not `continue` (lib.rs:1489-1494): every message
  still queued behind it is left in the mailbox until the next frame. A handler *error* uses
  `continue` correctly (lib.rs:1507). If you step the app one frame at a time and send a typo'd
  method name, the rest of that frame's batch silently defers.
- Responses are delivered with `force_send` (lib.rs:1490, :1510, :1518) — it never blocks the
  exclusive system.
- Watching handlers do not run in `process_remote_requests`; they are pushed onto
  `RemoteWatchingRequests` (lib.rs:1514-1519) and then re-run **once per frame, forever**, by
  `process_ongoing_watching_requests` (lib.rs:1527-1545). `Ok(None)` emits nothing. A closed
  client causes `sender.close()` and reaping by `remove_closed_watching_requests` (lib.rs:1562-1573).
- With `bevy_render` on, a parallel copy of all of this exists in `RenderApp`, inserted after
  `Render` in `RenderScheduleOrder` (lib.rs:874-881), served on port 15703.

---

## 6. Cost and caveats

### Feature plumbing

`bevy` → `bevy_remote = ["bevy_internal/bevy_remote"]` (`R/bevy-0.20.1/Cargo.toml:2817`) →
`bevy_remote = ["dep:bevy_remote", "serialize"]` (`R/bevy_internal-0.20.1/Cargo.toml:151-154`).
Note it force-enables `serialize` on `bevy_internal`.

`bevy_remote`'s own defaults (`R/bevy_remote-0.20.1/Cargo.toml:37-50`):

```toml
default = ["http", "bevy_asset", "bevy_render"]
http = ["dep:async-io", "dep:hyper", "dep:smol-hyper", "dep:http-body-util", "bevy_tasks/async-io"]
bevy_render = ["dep:bevy_render", "bevy_dev_tools/render"]
```

Unconditional dependencies (Cargo.toml:52-120): `anyhow`, `async-channel`, `bevy_app`,
`bevy_color`, `bevy_derive`, **`bevy_dev_tools` with `features = ["schedule_data"]`**, `bevy_ecs`
with `features = ["serialize"]`, `bevy_log`, `bevy_platform` (`std`, `serialize`), `bevy_reflect`,
`bevy_tasks`, `bevy_utils` with `features = ["debug"]`, `serde` (`derive`), `serde_json` ≥1.0.140.
Optional: `bevy_asset`, `bevy_render`.

Non-wasm HTTP extras (Cargo.toml:122-145): `async-io` 2, `http-body-util` 0.1,
`hyper` 1 with `["server", "http1"]`, `smol-hyper` 0.1.

The notable ones for a shipped build are **`bevy_dev_tools` (always, for `schedule.graph`)** and
**`bevy_utils/debug`** — both pulled in unconditionally, not behind a feature you can switch off,
and the hyper/async-io HTTP stack unless you turn off default features.

### Guards against shipping it

Searched for them; here is what exists:

- `#![cfg(not(target_family = "wasm"))]` on the HTTP transport (http.rs:11) and `cfg` gates on the
  wasm dependency block (Cargo.toml:122-145). That is a platform guard, not a release guard.
- **No `debug_assertions` gate, no `cfg(debug_assertions)` anywhere in the crate**, and no
  compile-time warning about production use.
- Nothing is enabled implicitly: `bevy_remote` is not in any `bevy` default feature group (it
  appears only at `R/bevy-0.20.1/Cargo.toml:2817`, in the `all-features` list at :3224/:4099, and
  as `required-features` on the four remote examples at :3426 and :4809). You opt in.

### Security

**A grep over the whole `bevy_remote-0.20.1/src` tree for `security|Security|untrusted|trusted|
localhost|firewall` returns no matches.** The crate says nothing about security anywhere in its
own docs. What the code establishes:

- It binds `127.0.0.1` by default (http.rs:60) and `with_address` can widen that (http.rs:167).
- There is no authentication, no token, no TLS, and no per-method allow-list in the transport —
  `handle_client` serves every connection it accepts (http.rs:285-301).
- Any client that can reach the port can spawn and despawn entities, insert and mutate arbitrary
  reflected components and resources, trigger events, and write messages (§2). That is the whole
  mutating half of the method table.

Treat the port as full remote code-equivalent control of the process.

---

## 7. Screenshots

### The types

`R/bevy_render-0.20.1/src/view/window/screenshot.rs`:

```rust
#[derive(Component, Deref, DerefMut, Reflect, Debug)]
#[reflect(Component, Debug)]
pub struct Screenshot(pub RenderTarget);                       // :82-84

#[derive(EntityEvent, Reflect, Deref, DerefMut, Debug)]
#[reflect(Debug, Event)]
pub struct ScreenshotCaptured {
    pub entity: Entity,
    #[deref]
    pub image: Image,
}                                                              // :51-57

#[derive(Component, Default)] pub struct Capturing;            // :87-88
#[derive(Component, Default)] pub struct Captured;             // :92-93
```

Constructors (screenshot.rs:96-114): `Screenshot::window(Entity)`,
`Screenshot::primary_window()`, `Screenshot::image(Handle<Image>)`,
`Screenshot::texture_view(ManualTextureViewHandle)`.

`ScreenshotPlugin` (screenshot.rs:463) registers both reflected types (screenshot.rs:470-471) and
is added by `WindowRenderPlugin` (`R/bevy_render-0.20.1/src/view/window/mod.rs:30`), so it is
present with `DefaultPlugins`. `trigger_screenshots` runs in `Update` (screenshot.rs:479) and
triggers `ScreenshotCaptured` once the render world sends the image back (screenshot.rs:259-267).

Documented behaviour, screenshot.rs:60-68: capture is **asynchronous** — the image is not
available on the frame the component is spawned — and the screenshot entity is **despawned after**
the event fires (`clear_screenshots`, screenshot.rs:255-257).

### Save to disk, in-process

`pub fn save_to_disk(path: impl AsRef<Path>) -> impl FnMut(On<ScreenshotCaptured>)`
(screenshot.rs:145). It is an observer closure. Canonical use, from the doc example at
screenshot.rs:72-80 and `R/bevy-0.20.1/examples/window/screenshot.rs:25-28`:

```rust
use bevy::render::view::screenshot::{save_to_disk, Capturing, Screenshot};

commands
    .spawn(Screenshot::primary_window())
    .observe(save_to_disk(path));
```

Format is chosen from the path extension via `ImageFormat::from_path` (screenshot.rs:150).
8-bit targets save to any format `image` supports. `Rgba16Float`/`Rgba32Float` targets keep their
range only in `.exr` (needs the `exr` cargo feature) and `.hdr`; any other extension clips to
`0..=1`, converts to 8-bit sRGB, and logs the warning *"Saving a floating point screenshot as
8-bit RGB. Values above 1.0 are clipped."* (screenshot.rs:138-143, :166-186). On success it logs
`"Screenshot saved to {}"` (screenshot.rs:204). Failures are `error!` logs, **not** panics or
`Result`s (screenshot.rs:207-211) — a blank-frame or save-failure check cannot rely on a return
value.

`Capturing` is the marker to poll for "a capture is still in flight"
(`R/bevy-0.20.1/examples/window/screenshot.rs:31-45`).

### Headless capture driven entirely over BRP

`R/bevy-0.20.1/examples/remote/integration_test.rs:36-93` does this with no custom method, no
in-game code, and no file written by the game:

1. `world.spawn_entity` with
   `{ "bevy_render::view::window::screenshot::Screenshot": {"Window": "Primary"} }` — the key is
   `type_name::<Screenshot>()`, the value is the serialised `RenderTarget` enum
   (integration_test.rs:41-50).
2. `world.observe+watch` with
   `BrpObserveParams { event: type_name::<ScreenshotCaptured>(), entity: Some(screenshot_entity) }`
   (integration_test.rs:53-61).
3. Read the SSE stream, strip the `"data: "` prefix, and take `result[0]`
   (integration_test.rs:64-75).
4. The event's `image` field is a fully serialised `bevy::image::Image`; dimensions are at
   `image["texture_descriptor"]["size"]["width"|"height"]` (integration_test.rs:76-81).
5. Decode and save client-side (integration_test.rs:84-89):

```rust
let image: bevy::image::Image = serde_json::from_value(image_data.clone())?;
let dyn_img = image.try_into_dynamic().expect("Failed to convert screenshot to dynamic image");
dyn_img.to_rgb8().save("screenshot.png")?;
```

**Blank-frame caveat, stated by upstream** (integration_test.rs:34-36):

> The window must be visible (not fully occluded) for the GPU to render content.
> If the window is hidden, the screenshot will be black.

For truly windowless rendering, `R/bevy-0.20.1/examples/app/headless_renderer.rs` renders to a
`RenderTarget::Image` and copies the GPU buffer out manually; its own header
(headless_renderer.rs:11-13) says that for a *single* screenshot
`bevy::render::view::window::screenshot::Screenshot` is the simpler path. An alternative that
avoids the occlusion problem without that machinery is `Screenshot::image(handle)`
(screenshot.rs:107) against a camera whose `RenderTarget` is an `Image`. **[UNVERIFIED]** — I read
the constructor but did not find an example exercising the image-target path end to end.

### Input injection alongside it

Same example, integration_test.rs:155-209: three `world.write_message` calls with
`message: type_name::<WindowEvent>()` and values
`{"CursorMoved": {window, position:[x,y], delta:null}}`, then
`{"MouseButtonInput": {button:"Left", state:"Pressed", window}}` and the matching `"Released"`.
Upstream's comments note the picking system needs both press and release to produce a
`PointerClick` (integration_test.rs:175-176) and that `CursorMoved` must come first so picking
knows where the pointer is (integration_test.rs:153-154).

Coordinate conversion, read from integration_test.rs:112-150: `UiGlobalTransform` serialises as a
flat 6-element `Affine2` array whose elements `[4]` and `[5]` are the node centre **in physical
pixels**; divide by `Window.resolution.scale_factor` (queried from the `Window` component) to get
the logical pixels that `CursorMoved` expects.
