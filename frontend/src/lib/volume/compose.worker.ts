// Web Worker: loads a phantom's bifti .zip and combines its tissues (handler.ts), off
// the page's thread. The NIfTI bytes go back transferred.
import { ComposeHandler, type ComposeRequest } from "./handler";

const handler = new ComposeHandler();

self.onmessage = async (e: MessageEvent<ComposeRequest>) => {
  const res = await handler.handle(e.data);
  (self as unknown as Worker).postMessage(res, res.ok ? [res.result.bytes] : []);
};
