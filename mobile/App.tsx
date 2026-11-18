import { StatusBar } from "expo-status-bar";
import * as DocumentPicker from "expo-document-picker";
import { File } from "expo-file-system";
import { useEffect, useRef, useState } from "react";
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Switch,
  Text,
  TextInput,
  View,
} from "react-native";
import { contextSize, loadCatalog, type ModelSpec } from "./src/core/models";
import { buildMessages } from "./src/core/prompts";
import { packHits } from "./src/core/retrieve";
import { selectModel } from "./src/core/select";
import { answerFromLibrary, Library, NoModelError, type AskResult, type Source } from "./src/core/session";
import { t, type Locale } from "./src/core/i18n";
import { openModel, type Engine } from "./src/llama/engine";
import { SAMPLES } from "./src/samples";
import {
  downloadVerified,
  loadLibrary,
  loadSettings,
  modelFile,
  modelIsPresent,
  saveLibrary,
  saveSettings,
  type PhoneSettings,
} from "./src/storage/files";

type Mode = "chat" | "summarize" | "rewrite" | "translate";
type Panel = "talk" | "files" | "model";

interface Turn {
  role: "user" | "assistant";
  content: string;
  speed?: number | null;
}

const MODES: Mode[] = ["chat", "summarize", "rewrite", "translate"];
const RAMS = [4, 6, 8, 12];

export default function App() {
  const catalog = useRef(loadCatalog()).current;
  const libraryRef = useRef(new Library());
  const engineRef = useRef<Engine | null>(null);
  const [ready, setReady] = useState(false);
  const [settings, setSettings] = useState<PhoneSettings>({ locale: "en", modelId: null, grounded: true, ramGb: null });
  const [mode, setMode] = useState<Mode>("chat");
  const [panel, setPanel] = useState<Panel>("talk");
  const [draft, setDraft] = useState("");
  const [note, setNote] = useState("");
  const [tone, setTone] = useState("formal");
  const [direction, setDirection] = useState("en-nl");
  const [documentId, setDocumentId] = useState("");
  const [messages, setMessages] = useState<Turn[]>([]);
  const [result, setResult] = useState<AskResult | null>(null);
  const [sources, setSources] = useState<Source[]>([]);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [loadedId, setLoadedId] = useState<string | null>(null);
  const [progress, setProgress] = useState<Record<string, number>>({});
  const [revision, setRevision] = useState(0);

  const locale: Locale = settings.locale === "nl" ? "nl" : "en";
  const selection = selectModel(catalog, settings.ramGb, settings.modelId);
  const library = libraryRef.current;
  void revision;

  useEffect(() => {
    let alive = true;
    (async () => {
      const [stored, saved] = await Promise.all([loadLibrary(), loadSettings()]);
      if (!alive) return;
      libraryRef.current = stored;
      setSettings(saved);
      setReady(true);
      setRevision((value) => value + 1);
    })().catch((err: Error) => setError(err.message));
    return () => {
      alive = false;
      void engineRef.current?.release();
    };
  }, []);

  async function persistSettings(next: PhoneSettings) {
    setSettings(next);
    await saveSettings(next);
  }

  async function persistLibrary() {
    setRevision((value) => value + 1);
    await saveLibrary(libraryRef.current);
  }

  async function importSamples() {
    for (const sample of SAMPLES) {
      if (!libraryRef.current.documents.some((doc) => doc.name === sample.name)) {
        libraryRef.current.addText(sample.name, sample.text);
      }
    }
    setDraft(t(locale, "askSample"));
    setMode("chat");
    setPanel("talk");
    await persistLibrary();
  }

  async function importFiles() {
    const picked = await DocumentPicker.getDocumentAsync({
      multiple: true,
      copyToCacheDirectory: true,
      type: ["application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "text/plain", "text/markdown", "*/*"],
    });
    if (picked.canceled) return;
    setError("");
    try {
      for (const asset of picked.assets) {
        const bytes = new Uint8Array(await new File(asset.uri).arrayBuffer());
        if (bytes.byteLength > 20_000_000) throw new Error(t(locale, "emptyFile"));
        libraryRef.current.addBytes(asset.name, bytes);
      }
      await persistLibrary();
    } catch (err) {
      setError(err instanceof Error ? err.message : t(locale, "unsupported"));
    }
  }

  async function saveNote() {
    const text = note.trim();
    if (!text) return;
    libraryRef.current.addText(`${t(locale, "noteName")}.md`, text);
    setNote("");
    await persistLibrary();
  }

  async function removeDoc(id: string) {
    libraryRef.current.delete(id);
    if (documentId === id) setDocumentId("");
    await persistLibrary();
  }

  async function download(spec: { id: string; url: string; file: string; sha256: string; bytes: number }) {
    setError("");
    setProgress((current) => ({ ...current, [spec.id]: 0 }));
    try {
      await downloadVerified(spec, (done, total) => {
        setProgress((current) => ({ ...current, [spec.id]: total > 0 ? done / total : 0 }));
      });
      setProgress((current) => ({ ...current, [spec.id]: 1 }));
    } catch (err) {
      setError(err instanceof Error && err.message === "checksum" ? t(locale, "checksum") : t(locale, "failed"));
    }
  }

  async function useModel(spec: ModelSpec) {
    setBusy(true);
    setError("");
    try {
      if (engineRef.current) {
        await engineRef.current.release();
        engineRef.current = null;
      }
      const file = modelFile(spec);
      engineRef.current = await openModel(file.uri, contextSize(spec, settings.ramGb));
      setLoadedId(spec.id);
      await persistSettings({ ...settings, modelId: spec.id });
    } catch (err) {
      setError(err instanceof Error ? err.message : t(locale, "startFailed"));
    } finally {
      setBusy(false);
    }
  }

  async function ask() {
    const text = draft.trim();
    const doc = mode === "summarize" ? libraryRef.current.get(documentId) : undefined;
    if (!text && !doc) return;
    setBusy(true);
    setError("");
    const history = messages.map((turn) => ({ role: turn.role, content: turn.content }));
    try {
      if (!engineRef.current) {
        const excerpt = answerFromLibrary(
          libraryRef.current,
          { mode, text, locale, grounded: settings.grounded, documentId: doc?.id },
          selection.model.sourceBudgetChars,
        );
        show(text, excerpt);
        return;
      }
      const hits = mode === "chat" && settings.grounded
        ? packHits(libraryRef.current.search(text, 4), selection.model.sourceBudgetChars)
        : [];
      const body = mode === "summarize" && doc ? doc.text : text;
      const messagesForModel = buildMessages({
        mode,
        text: body,
        locale,
        sources: hits,
        tone,
        direction,
        history,
      });
      const temperature = mode === "chat" ? (hits.length ? 0.2 : 0.7) : mode === "translate" ? 0.1 : mode === "rewrite" ? 0.4 : 0.2;
      const maxTokens = mode === "translate" ? 600 : mode === "rewrite" ? 500 : 400;
      const out = await engineRef.current.complete(messagesForModel, { maxTokens, temperature });
      const answered: AskResult = {
        answer: out.text,
        engine: "excerpt",
        sources: hits.map((hit) => ({
          n: hit.n,
          docId: hit.chunk.docId,
          docName: hit.chunk.docName,
          text: hit.chunk.text,
          score: Math.round(hit.score * 10000) / 10000,
        })),
        warning: null,
      };
      show(text, { ...answered, speed: out.tokensPerSecond } as AskResult & { speed?: number | null });
    } catch (err) {
      setError(err instanceof NoModelError || err instanceof Error ? err.message : t(locale, "failed"));
    } finally {
      setBusy(false);
    }
  }

  function show(text: string, answered: AskResult & { speed?: number | null }) {
    if (mode === "chat") {
      setMessages((current) => [
        ...current,
        { role: "user", content: text },
        { role: "assistant", content: answered.answer, speed: answered.speed },
      ]);
      setDraft("");
    } else {
      setResult(answered);
    }
    setSources(answered.sources);
  }

  const action = mode === "chat" ? "send" : mode === "summarize" ? "summarizeAction" : mode === "rewrite" ? "draft" : "translateAction";

  return (
    <KeyboardAvoidingView style={styles.screen} behavior={Platform.OS === "ios" ? "padding" : undefined}>
      <StatusBar style="dark" />
      <View style={styles.header}>
        <View>
          <Text style={styles.word}>Chatter</Text>
          <Text style={styles.tagline}>{t(locale, "tagline")}</Text>
        </View>
        <View style={styles.headerTools}>
          <Text style={styles.pill}>{t(locale, "offline")}</Text>
          <View style={styles.lang}>
            {(["en", "nl"] as const).map((code) => (
              <Pressable key={code} onPress={() => persistSettings({ ...settings, locale: code })} style={locale === code ? styles.langOn : styles.langOff}>
                <Text style={locale === code ? styles.langOnText : styles.langOffText}>{code.toUpperCase()}</Text>
              </Pressable>
            ))}
          </View>
        </View>
      </View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.modes}>
        {MODES.map((item) => (
          <Pressable key={item} onPress={() => { setMode(item); setPanel("talk"); setResult(null); }} style={mode === item && panel === "talk" ? styles.modeOn : styles.modeOff}>
            <Text style={mode === item && panel === "talk" ? styles.modeOnText : styles.modeOffText}>{t(locale, item)}</Text>
          </Pressable>
        ))}
        <Pressable onPress={() => setPanel("files")} style={panel === "files" ? styles.modeOn : styles.modeOff}>
          <Text style={panel === "files" ? styles.modeOnText : styles.modeOffText}>{t(locale, "library")}</Text>
        </Pressable>
        <Pressable onPress={() => setPanel("model")} style={panel === "model" ? styles.modeOn : styles.modeOff}>
          <Text style={panel === "model" ? styles.modeOnText : styles.modeOffText}>{t(locale, "model")}</Text>
        </Pressable>
      </ScrollView>
      {error ? <Text style={styles.error}>{error}</Text> : null}
      {!ready ? <Text style={styles.hint}>{t(locale, "booting")}</Text> : null}
      <ScrollView style={styles.stage} contentContainerStyle={styles.stageContent} keyboardShouldPersistTaps="handled">
        {panel === "talk" && mode === "chat" && messages.length === 0 ? <Text style={styles.empty}>{t(locale, "emptyChat")}</Text> : null}
        {panel === "talk" && mode === "chat" && messages.map((turn, index) => (
          <View key={`${turn.role}-${index}`} style={styles.msg}>
            <Text style={styles.who}>{turn.role === "user" ? t(locale, "you") : t(locale, "assistant")}</Text>
            <Text style={styles.body}>{turn.content}</Text>
            {turn.speed ? <Text style={styles.meta}>{t(locale, "speed", { n: turn.speed })}</Text> : null}
          </View>
        ))}
        {panel === "talk" && mode !== "chat" && result ? (
          <View style={styles.msg}>
            <Text style={styles.who}>{t(locale, "assistant")}</Text>
            <Text style={styles.body}>{result.answer}</Text>
          </View>
        ) : null}
        {panel === "talk" && sources.map((source) => (
          <View key={`${source.docId}-${source.n}`} style={styles.card}>
            <Text style={styles.cardTitle}>[{source.n}] {source.docName}</Text>
            <Text style={styles.excerpt}>{source.text}</Text>
          </View>
        ))}
        {panel === "files" ? (
          <View>
            <Text style={styles.emptySmall}>{library.documents.length ? t(locale, "documents", { n: library.documents.length }) : t(locale, "emptyLibrary")}</Text>
            {library.documents.map((doc) => (
              <View key={doc.id} style={styles.fileRow}>
                <View style={{ flex: 1 }}>
                  <Text style={styles.cardTitle}>{doc.name}</Text>
                  <Text style={styles.meta}>{doc.chars}</Text>
                </View>
                <Pressable onPress={() => removeDoc(doc.id)}><Text style={styles.link}>{t(locale, "delete")}</Text></Pressable>
              </View>
            ))}
            <View style={styles.row}>
              <Pressable style={styles.ghost} onPress={importFiles}><Text>{t(locale, "importFiles")}</Text></Pressable>
              {!library.documents.length ? <Pressable style={styles.primary} onPress={importSamples}><Text style={styles.primaryText}>{t(locale, "sample")}</Text></Pressable> : null}
            </View>
            <Text style={styles.hint}>{t(locale, "sampleHelp")}</Text>
            <TextInput value={note} onChangeText={setNote} placeholder={t(locale, "placeholderPaste")} placeholderTextColor="#8a7d6d" style={styles.input} multiline />
            <Pressable style={styles.ghost} onPress={saveNote}><Text>{t(locale, "saveNote")}</Text></Pressable>
          </View>
        ) : null}
        {panel === "model" ? (
          <View>
            <Text style={styles.hint}>{settings.ramGb == null ? t(locale, "ramUnknown") : `${t(locale, "ram")} ${settings.ramGb} GB`}</Text>
            <Text style={styles.hint}>{selection.reason}</Text>
            {selection.warning ? <Text style={styles.warn}>{selection.warning}</Text> : null}
            <View style={styles.row}>
              <Pressable style={settings.ramGb == null ? styles.modeOn : styles.modeOff} onPress={() => persistSettings({ ...settings, ramGb: null })}>
                <Text style={settings.ramGb == null ? styles.modeOnText : styles.modeOffText}>?</Text>
              </Pressable>
              {RAMS.map((ram) => (
                <Pressable key={ram} style={settings.ramGb === ram ? styles.modeOn : styles.modeOff} onPress={() => persistSettings({ ...settings, ramGb: ram, modelId: null })}>
                  <Text style={settings.ramGb === ram ? styles.modeOnText : styles.modeOffText}>{ram} GB</Text>
                </Pressable>
              ))}
            </View>
            {catalog.ordered.map((model) => (
              <ModelCard
                key={model.id}
                model={model}
                locale={locale}
                present={modelIsPresent(model)}
                active={loadedId === model.id}
                recommended={selectModel(catalog, settings.ramGb).model.id === model.id}
                ratio={progress[model.id]}
                onDownload={() => download(model)}
                onUse={() => useModel(model)}
              />
            ))}
            <Text style={styles.section}>{t(locale, "embedTitle")}</Text>
            <Text style={styles.hint}>{t(locale, "embedBody")}</Text>
            <Text style={styles.hint}>{t(locale, "wordIndex")}</Text>
            <Pressable style={styles.ghost} onPress={() => download(catalog.embedding)}>
              <Text>{modelIsPresent(catalog.embedding) ? t(locale, "downloaded") : t(locale, "download")}</Text>
            </Pressable>
            <Text style={styles.section}>{t(locale, "aboutTitle")}</Text>
            <Text style={styles.hint}>{t(locale, "joke")}</Text>
            <Text style={styles.disclaimer}>{t(locale, "disclaimer")}</Text>
            <Text style={styles.hint}>{t(locale, "privacy")}</Text>
          </View>
        ) : null}
      </ScrollView>
      {panel === "talk" ? (
        <View style={styles.composer}>
          {mode === "chat" ? (
            <View style={styles.row}>
              <Text style={styles.hint}>{t(locale, "grounded")}</Text>
              <Switch value={settings.grounded} onValueChange={(grounded) => persistSettings({ ...settings, grounded })} trackColor={{ true: "#1e4a3e" }} />
            </View>
          ) : null}
          {mode === "rewrite" ? (
            <View style={styles.row}>
              {(["formal", "friendly", "shorter"] as const).map((item) => (
                <Pressable key={item} onPress={() => setTone(item)} style={tone === item ? styles.modeOn : styles.modeOff}>
                  <Text style={tone === item ? styles.modeOnText : styles.modeOffText}>{t(locale, item)}</Text>
                </Pressable>
              ))}
            </View>
          ) : null}
          {mode === "translate" ? (
            <View style={styles.row}>
              <Pressable onPress={() => setDirection("en-nl")} style={direction === "en-nl" ? styles.modeOn : styles.modeOff}><Text style={direction === "en-nl" ? styles.modeOnText : styles.modeOffText}>{t(locale, "toDutch")}</Text></Pressable>
              <Pressable onPress={() => setDirection("nl-en")} style={direction === "nl-en" ? styles.modeOn : styles.modeOff}><Text style={direction === "nl-en" ? styles.modeOnText : styles.modeOffText}>{t(locale, "toEnglish")}</Text></Pressable>
            </View>
          ) : null}
          {mode === "summarize" && library.documents.length ? (
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={styles.row}>
              <Pressable onPress={() => setDocumentId("")} style={documentId === "" ? styles.modeOn : styles.modeOff}><Text style={documentId === "" ? styles.modeOnText : styles.modeOffText}>{t(locale, "pastedText")}</Text></Pressable>
              {library.documents.map((doc) => (
                <Pressable key={doc.id} onPress={() => setDocumentId(doc.id)} style={documentId === doc.id ? styles.modeOn : styles.modeOff}>
                  <Text style={documentId === doc.id ? styles.modeOnText : styles.modeOffText}>{doc.name}</Text>
                </Pressable>
              ))}
            </ScrollView>
          ) : null}
          <TextInput
            value={draft}
            onChangeText={setDraft}
            placeholder={mode === "chat" ? t(locale, "placeholderChat") : t(locale, "placeholderPaste")}
            placeholderTextColor="#8a7d6d"
            style={styles.input}
            multiline
          />
          <View style={styles.row}>
            <Pressable style={styles.primary} onPress={ask} disabled={busy}>
              <Text style={styles.primaryText}>{busy ? t(locale, "thinking") : t(locale, action)}</Text>
            </Pressable>
            {mode === "chat" ? (
              <Pressable onPress={() => { setMessages([]); setSources([]); }}><Text style={styles.link}>{t(locale, "newChat")}</Text></Pressable>
            ) : null}
          </View>
        </View>
      ) : null}
    </KeyboardAvoidingView>
  );
}

function ModelCard(props: {
  model: ModelSpec;
  locale: Locale;
  present: boolean;
  active: boolean;
  recommended: boolean;
  ratio?: number;
  onDownload: () => void;
  onUse: () => void;
}) {
  const { model, locale } = props;
  return (
    <View style={[styles.card, props.active && styles.cardOn]}>
      <Text style={styles.cardTitle}>{model.name}</Text>
      <Text style={styles.meta}>{model.parameters} · {model.quant} · {model.license}</Text>
      {props.recommended ? <Text style={styles.badge}>{t(locale, "recommended")}</Text> : null}
      {props.active ? <Text style={styles.badge}>{t(locale, "inUse")}</Text> : null}
      {props.ratio != null && props.ratio < 1 ? <View style={styles.track}><View style={[styles.bar, { width: `${Math.round(props.ratio * 100)}%` }]} /></View> : null}
      {!props.present ? (
        <Pressable style={styles.ghost} onPress={props.onDownload}><Text>{t(locale, "download")}</Text></Pressable>
      ) : !props.active ? (
        <Pressable style={styles.ghost} onPress={props.onUse}><Text>{t(locale, "useModel")}</Text></Pressable>
      ) : null}
    </View>
  );
}

const styles = StyleSheet.create({
  screen: { flex: 1, backgroundColor: "#f4eee4", paddingTop: 48 },
  header: { paddingHorizontal: 18, paddingBottom: 8, flexDirection: "row", justifyContent: "space-between", alignItems: "flex-end" },
  word: { fontSize: 32, color: "#1c1712", fontFamily: Platform.select({ ios: "Georgia", android: "serif" }) },
  tagline: { color: "#5c5146", marginTop: 2, maxWidth: 220 },
  headerTools: { alignItems: "flex-end", gap: 8 },
  pill: { color: "#1e4a3e", backgroundColor: "#e4f0eb", overflow: "hidden", borderRadius: 99, paddingHorizontal: 10, paddingVertical: 4, fontSize: 12 },
  lang: { flexDirection: "row", borderWidth: 1, borderColor: "#e3d8c8", borderRadius: 99, overflow: "hidden" },
  langOn: { backgroundColor: "#1c1712", paddingHorizontal: 10, paddingVertical: 6 },
  langOff: { paddingHorizontal: 10, paddingVertical: 6 },
  langOnText: { color: "#fbf7f0" },
  langOffText: { color: "#1c1712" },
  modes: { paddingHorizontal: 14, paddingVertical: 8, gap: 8 },
  modeOn: { backgroundColor: "#1c1712", borderRadius: 99, paddingHorizontal: 12, paddingVertical: 7 },
  modeOff: { borderRadius: 99, paddingHorizontal: 12, paddingVertical: 7, borderWidth: 1, borderColor: "#e3d8c8" },
  modeOnText: { color: "#fbf7f0" },
  modeOffText: { color: "#5c5146" },
  stage: { flex: 1 },
  stageContent: { padding: 18, gap: 10 },
  empty: { fontSize: 26, lineHeight: 32, color: "#1c1712", fontFamily: Platform.select({ ios: "Georgia", android: "serif" }), marginVertical: 12 },
  emptySmall: { color: "#5c5146", marginBottom: 8, lineHeight: 20 },
  msg: { borderTopWidth: 1, borderTopColor: "#e3d8c8", paddingTop: 10 },
  who: { fontSize: 11, letterSpacing: 1.4, textTransform: "uppercase", color: "#5c5146", marginBottom: 4 },
  body: { color: "#1c1712", lineHeight: 22 },
  hint: { color: "#5c5146", lineHeight: 20, marginVertical: 6 },
  warn: { backgroundColor: "#f8ecd2", color: "#7a4e10", padding: 10, borderRadius: 12, overflow: "hidden" },
  error: { backgroundColor: "#f8e4df", color: "#8d2a22", marginHorizontal: 18, padding: 10, borderRadius: 12, overflow: "hidden" },
  card: { backgroundColor: "#fbf7f0", borderWidth: 1, borderColor: "#e3d8c8", borderRadius: 16, padding: 12, marginTop: 8 },
  cardOn: { borderColor: "#1c1712" },
  cardTitle: { color: "#1c1712", fontWeight: "600" },
  excerpt: { fontFamily: Platform.select({ ios: "Georgia", android: "serif" }), marginTop: 6, lineHeight: 20, color: "#1c1712" },
  meta: { color: "#5c5146", fontSize: 12, marginTop: 4 },
  badge: { color: "#1e4a3e", marginTop: 4 },
  fileRow: { flexDirection: "row", alignItems: "center", gap: 8, paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: "#e3d8c8" },
  row: { flexDirection: "row", flexWrap: "wrap", gap: 8, alignItems: "center", marginVertical: 8 },
  composer: { borderTopWidth: 1, borderTopColor: "#e3d8c8", padding: 14, gap: 8 },
  input: { minHeight: 72, borderWidth: 1, borderColor: "#e3d8c8", borderRadius: 14, padding: 12, backgroundColor: "#fbf7f0", color: "#1c1712", textAlignVertical: "top" },
  primary: { backgroundColor: "#c4491d", borderRadius: 99, paddingHorizontal: 16, paddingVertical: 10 },
  primaryText: { color: "#fffaf6" },
  ghost: { borderWidth: 1, borderColor: "#1c1712", borderRadius: 99, paddingHorizontal: 14, paddingVertical: 8, alignSelf: "flex-start" },
  link: { color: "#5c5146", textDecorationLine: "underline" },
  section: { marginTop: 16, fontSize: 18, color: "#1c1712", fontFamily: Platform.select({ ios: "Georgia", android: "serif" }) },
  disclaimer: { color: "#1c1712", fontWeight: "600", marginVertical: 6 },
  track: { height: 4, backgroundColor: "#e3d8c8", borderRadius: 99, marginVertical: 8, overflow: "hidden" },
  bar: { height: 4, backgroundColor: "#c4491d" },
});
