import { initLlama, type LlamaContext } from "llama.rn";
import { stripThink, type ChatMessage } from "../core/prompts";

export interface Engine {
  complete(
    messages: ChatMessage[],
    options: { maxTokens: number; temperature: number },
  ): Promise<{ text: string; tokensPerSecond: number | null }>;
  release(): Promise<void>;
}

export async function openModel(
  path: string,
  contextSize: number,
  onProgress?: (progress: number) => void,
): Promise<Engine> {
  const model = path.startsWith("file://") || path.startsWith("content://") ? path : `file://${path}`;
  const context: LlamaContext = await initLlama(
    {
      model,
      n_ctx: contextSize,
      n_gpu_layers: 99,
      embedding: false,
    },
    onProgress,
  );
  return {
    async complete(messages, options) {
      const result = await context.completion({
        messages,
        n_predict: options.maxTokens,
        temperature: options.temperature,
        stop: ["<|im_end|>"],
      });
      const speed = result.timings?.predicted_per_second;
      return {
        text: stripThink(result.text || result.content || ""),
        tokensPerSecond: speed ? Math.round(speed * 10) / 10 : null,
      };
    },
    async release() {
      await context.release();
    },
  };
}
