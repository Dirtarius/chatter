import { Directory, File, Paths } from "expo-file-system";
import type { ModelSpec } from "../core/models";
import { Library } from "../core/session";
import { Sha256Hasher } from "../core/sha256";

export interface PhoneSettings {
  locale: "en" | "nl";
  modelId: string | null;
  grounded: boolean;
  ramGb: number | null;
}

const DEFAULTS: PhoneSettings = { locale: "en", modelId: null, grounded: true, ramGb: null };

function root(): Directory {
  const dir = new Directory(Paths.document, "chatter");
  if (!dir.exists) dir.create();
  return dir;
}

function modelsDir(): Directory {
  const dir = new Directory(root(), "models");
  if (!dir.exists) dir.create();
  return dir;
}

async function readJson<T>(name: string): Promise<T | null> {
  const file = new File(root(), name);
  if (!file.exists) return null;
  return JSON.parse(await file.text()) as T;
}

async function writeJson(name: string, value: unknown): Promise<void> {
  const file = new File(root(), name);
  if (!file.exists) file.create();
  await file.write(JSON.stringify(value));
}

export async function loadLibrary(): Promise<Library> {
  const raw = await readJson<unknown>("library.json");
  if (!raw) return new Library();
  return Library.fromJSON(JSON.stringify(raw));
}

export async function saveLibrary(library: Library): Promise<void> {
  await writeJson("library.json", library.toJSON());
}

export async function loadSettings(): Promise<PhoneSettings> {
  return { ...DEFAULTS, ...(await readJson<Partial<PhoneSettings>>("settings.json")) };
}

export async function saveSettings(settings: PhoneSettings): Promise<void> {
  await writeJson("settings.json", settings);
}

export function modelFile(spec: { file: string }): File {
  return new File(modelsDir(), spec.file);
}

export function modelIsPresent(spec: { file: string; bytes: number }): boolean {
  const file = modelFile(spec);
  return file.exists && file.size === spec.bytes;
}

export async function downloadVerified(
  spec: Pick<ModelSpec, "url" | "file" | "sha256" | "bytes">,
  onProgress?: (done: number, total: number) => void,
): Promise<File> {
  const dest = modelFile(spec);
  await File.downloadFileAsync(spec.url, dest, {
    idempotent: true,
    headers: { "User-Agent": "Chatter/0.1", "Accept-Encoding": "identity" },
    onProgress: ({ bytesWritten, totalBytes }) => onProgress?.(bytesWritten, totalBytes),
  });
  const hasher = new Sha256Hasher();
  const reader = dest.readableStream().getReader();
  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    hasher.update(value);
  }
  if (hasher.hex() !== spec.sha256.toLowerCase()) {
    if (dest.exists) dest.delete();
    throw new Error("checksum");
  }
  return dest;
}
