# Architecture and Reliability

## Component boundaries

```mermaid
flowchart TB
  subgraph Web[Browser and static frontend]
    React[React routes and UI state]
    APIClient[REST client]
    WSClient[Batch WebSocket hook]
  end
  subgraph Server[One FastAPI process]
    Routes[Versioned API routes]
    Upload[Upload validation and staging]
    Jobs[JobManager and bounded batch executor]
    Engine[ConcurrentImageProcessor]
    Admission[FIFOByteBudget]
    ImagePool[ThreadPoolExecutor]
    Transform[PipelineExecutor and Pillow transforms]
    Events[Bounded BatchEventHub]
    Storage[Temporary source and result files]
  end
  React --> APIClient --> Routes
  WSClient <-->|wss / ws| Routes
  Routes --> Upload --> Jobs --> Engine --> Admission --> ImagePool --> Transform
  Upload --> Storage
  Transform --> Storage
  Engine -->|thread-safe publish| Events --> Routes
```

The frontend handles presentation and sends ordered transformation configuration. FastAPI routes validate request data and delegate orchestration to services. The engine imports neither FastAPI nor frontend modules. Upload processing writes to managed per-batch directories and uses server-generated file names.

## Worker execution and result ordering

`JobManager` bounds simultaneous batch jobs and queued submissions. Within a batch, `ConcurrentImageProcessor` enumerates input images in submission order, assigns a sequence ID, and submits admitted work to a `ThreadPoolExecutor(max_workers=...)`. A worker runs its image's transformations one at a time through the existing pipeline. Different workers can run different images concurrently.

Each future is associated with its sequence ID. Completion callbacks update that image's status and output, while the final engine result is assembled by sequence ID rather than completion order. Exceptions are converted into per-image failed results. A bad image does not cancel the rest of the batch.

## FIFO and memory reservations

The processor measures one input at a time and reserves its original-data size before submitting that image. The `FIFOByteBudget` uses a condition variable and a FIFO sequence queue. Only its head may claim newly available capacity, so a later small input cannot bypass a blocked earlier input. If one image is larger than the entire configured budget, it fails without reserving bytes.

Each admitted sequence owns exactly one reservation. Successful and failed worker paths release it in `finally`. Scheduling failures also release before marking the image failed. The budget reports total, available, peak, waiting, admitted, and rejected metrics under the same synchronization lock.

The reservation measures original input data. Pillow decode buffers, transformed copies, encoded output, Python objects, and other process memory are outside the reservation. It is not an OS RAM guarantee.

## Live event path

Worker and service callbacks synchronously publish lightweight event dictionaries to `BatchEventHub`. They do not invoke async WebSocket methods from worker threads. The hub schedules at most a coalesced thread-safe callback per batch onto the event loop and fans out to bounded subscriber queues. Metric events may be coalesced/dropped for slow consumers; processing workers never wait on socket writes. Each WebSocket connection receives an initial batch/image/resource snapshot and then live events. The frontend reconnects with bounded backoff and switches to REST polling if it cannot reconnect.

## Process-local state and deployment shape

The in-memory job manager, event hub, batch executor, and image engine are local to one Python process. Run a single Uvicorn worker and one backend instance for this architecture. Multiple processes or replicas would have independent jobs and event hubs, and a client could connect to an instance that does not own its batch. Restarting the process loses job metadata and active work. Temporary files are also ephemeral unless an operator separately mounts storage, and such a mount alone does not make job state durable.

