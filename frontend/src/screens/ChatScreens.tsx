/** Inbox and thread. Live over a socket, with polling as the safety net. */
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  ActivityIndicator, Alert, FlatList, KeyboardAvoidingView, Platform, StyleSheet, Text, TextInput,
  TouchableOpacity, View,
} from 'react-native';
import {
  createAudioPlayer, RecordingPresets, setAudioModeAsync,
  useAudioRecorder, useAudioRecorderState,
} from 'expo-audio';
import { ensureMicrophonePermission } from '@utils/permissions';
import type { AudioPlayer } from 'expo-audio';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { NavigationProp, RouteProp } from '@react-navigation/native';
import { useTradeFairColors, type TradeFairColors } from '@theme';
import { MaterialIcons } from '@expo/vector-icons';
import { formatNaira, formatRelativeTime } from '@utils/format';
import { apiService } from '../services/api';
import { formatDuration, MAX_VOICE_SECONDS, MIN_VOICE_SECONDS } from '../utils/duration';
import { loadEntitlements } from '../utils/entitlements';
import type { ChatMessage, Conversation } from '../services/api';

// Android Messages screen styles. Local to this file.
const ci = StyleSheet.create({
  flex: { flex: 1, minWidth: 0 },
  band: { borderBottomLeftRadius: 28, borderBottomRightRadius: 28, padding: 16, paddingBottom: 22 },
  bandTop: { flexDirection: 'row', alignItems: 'center', gap: 12 },
  backBtn: { width: 36, height: 36, borderRadius: 18, backgroundColor: 'rgba(255,255,255,0.16)', alignItems: 'center', justifyContent: 'center' },
  bandTitle: { color: '#FFFFFF', fontSize: 20, fontWeight: '700' },
  bandSub: { color: 'rgba(255,255,255,0.84)', fontSize: 13 },
  unreadPill: { backgroundColor: '#FDE400', borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4 },
  unreadPillText: { color: '#201C00', fontSize: 12, fontWeight: '700' },
  list: { padding: 16, gap: 10 },
  card: { flexDirection: 'row', alignItems: 'center', gap: 12, padding: 14, borderWidth: 1, borderRadius: 16, elevation: 1 },
  avatar: { width: 48, height: 48, borderRadius: 24, alignItems: 'center', justifyContent: 'center', borderWidth: 2 },
  avatarText: { fontSize: 17, fontWeight: '700' },
  nameRow: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  name: { flex: 1, fontSize: 15 },
  time: { fontSize: 12 },
  orderTag: { alignSelf: 'flex-start', borderRadius: 6, paddingHorizontal: 7, paddingVertical: 2, marginTop: 4 },
  orderTagText: { fontSize: 12, fontWeight: '600' },
  unreadDot: { width: 24, height: 24, borderRadius: 12, backgroundColor: '#FDE400', alignItems: 'center', justifyContent: 'center' },
  unreadDotText: { color: '#201C00', fontSize: 12, fontWeight: '700' },
  threadAvatar: { width: 34, height: 34, borderRadius: 17, borderWidth: 1.5, borderColor: '#FDE400', backgroundColor: 'rgba(255,255,255,0.16)', alignItems: 'center', justifyContent: 'center' },
  threadAvatarText: { color: '#FFFFFF', fontSize: 14, fontWeight: '700' },
  bubbleShape: { maxWidth: '80%', padding: 10 },
  bubbleMine: { borderTopLeftRadius: 16, borderTopRightRadius: 16, borderBottomLeftRadius: 16, borderBottomRightRadius: 4 },
  bubbleTheirs: { borderTopLeftRadius: 16, borderTopRightRadius: 16, borderBottomLeftRadius: 4, borderBottomRightRadius: 16 },
  composer: { borderTopWidth: StyleSheet.hairlineWidth },
  pillInput: { minHeight: 44, borderRadius: 24, borderWidth: 1, paddingHorizontal: 16, paddingVertical: 10 },
  goldBtn: { width: 44, height: 44, borderRadius: 22, backgroundColor: '#FDE400', alignItems: 'center', justifyContent: 'center' },
});

export const ChatInboxScreen: React.FC<{ navigation: NavigationProp<any> }> = ({ navigation }) => {
  const c = useTradeFairColors();
  const styles = useMemo(() => makeStyles(c), [c]);
  const [rows, setRows] = useState<Conversation[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    const res = await apiService.listConversations();
    if (res.success && res.data) {
      setRows(res.data);
      setError(null);
    } else {
      setError(res.error ?? 'Could not load messages.');
    }
  }, []);

  useEffect(() => {
    load();
    let stop = () => {};
    apiService.openChatSocket(() => load()).then((close) => (stop = close));
    const timer = setInterval(load, 15000);
    return () => {
      stop();
      clearInterval(timer);
    };
  }, [load]);

  return (
    <SafeAreaView style={styles.safe}>
      {/* Android Messages header: emerald band, white title, gold unread pill. */}
      <View style={[ci.band, { backgroundColor: c.primary }]}>
        <View style={ci.bandTop}>
          <TouchableOpacity onPress={() => navigation.goBack()} accessibilityRole="button" style={ci.backBtn} accessibilityLabel="Go back">
            <MaterialIcons name="arrow-back" size={20} color="#FFFFFF" />
          </TouchableOpacity>
          <View style={ci.flex}>
            <Text style={ci.bandTitle}>Messages</Text>
            <Text style={ci.bandSub}>{rows ? `${rows.length} active threads` : ' '}</Text>
          </View>
          {rows && rows.some((r) => r.unread > 0) ? (
            <View style={ci.unreadPill}>
              <Text style={ci.unreadPillText}>{`${rows.filter((r) => r.unread > 0).length} unread`}</Text>
            </View>
          ) : null}
        </View>
      </View>
      {error ? (
        <View style={styles.center}>
          <Text style={styles.error}>{error}</Text>
          <TouchableOpacity onPress={load}>
            <Text style={styles.link}>Try again</Text>
          </TouchableOpacity>
        </View>
      ) : rows === null ? (
        <View style={styles.center}>
          <ActivityIndicator color={c.primary} />
        </View>
      ) : (
        <FlatList
          data={rows}
          keyExtractor={(c) => c.id}
          ListEmptyComponent={<Text style={styles.empty}>No conversations yet.</Text>}
          contentContainerStyle={ci.list}
          renderItem={({ item }) => {
            const name = item.side === 'seller' ? item.buyer.name : item.business.name;
            const unread = item.unread > 0;
            return (
              // Android conversation card: 16dp surface, 48dp initial avatar, unread rows get a gold ring.
              <TouchableOpacity
                style={[ci.card, { backgroundColor: c.surface, borderColor: unread ? c.primary : c.divider }]}
                onPress={() => navigation.navigate('ChatThread', { conversation: item })}
              >
                <View style={[ci.avatar, { backgroundColor: unread ? c.primaryContainer : c.secondaryContainer, borderColor: unread ? '#FDE400' : 'transparent' }]}>
                  <Text style={[ci.avatarText, { color: unread ? c.onPrimaryContainer : c.onSecondaryContainer }]}>{(name || '?').charAt(0).toUpperCase()}</Text>
                </View>
                <View style={ci.flex}>
                  <View style={ci.nameRow}>
                    <Text style={[ci.name, { color: c.onSurface, fontWeight: unread ? '700' : '600' }]} numberOfLines={1}>{name}</Text>
                    <Text style={[ci.time, { color: unread ? c.primary : c.onSurfaceVariant }]}>{formatRelativeTime(item.last_message_at)}</Text>
                  </View>
                  <Text style={styles.preview} numberOfLines={1}>
                    {item.last_message ?? 'No messages yet'}
                  </Text>
                  {item.order_id ? (
                    <View style={[ci.orderTag, { backgroundColor: c.secondaryContainer }]}>
                      <Text style={[ci.orderTagText, { color: c.onSecondaryContainer }]}>Order</Text>
                    </View>
                  ) : null}
                </View>
                {unread ? (
                  <View style={ci.unreadDot}>
                    <Text style={ci.unreadDotText}>{item.unread}</Text>
                  </View>
                ) : null}
              </TouchableOpacity>
            );
          }}
        />
      )}
    </SafeAreaView>
  );
};

/** Plays one voice note. The player is created on first tap, so a long thread loads nothing up front. */
const VoiceBubble: React.FC<{ attachmentId: string; mine: boolean }> = ({ attachmentId, mine }) => {
  const c = useTradeFairColors();
  const styles = useMemo(() => makeStyles(c), [c]);
  const player = useRef<AudioPlayer | null>(null);
  const [playing, setPlaying] = useState(false);
  const [seconds, setSeconds] = useState<number | null>(null);
  const [failed, setFailed] = useState(false);

  useEffect(
    () => () => {
      player.current?.remove();
      player.current = null;
    },
    [],
  );

  const toggle = async () => {
    try {
      if (!player.current) {
        const source = await apiService.attachmentSource(attachmentId);
        await setAudioModeAsync({ playsInSilentMode: true });
        const p = createAudioPlayer(source);
        p.addListener('playbackStatusUpdate', (status) => {
          setPlaying(status.playing);
          if (status.duration > 0) setSeconds(status.duration);
          if (status.didJustFinish) {
            setPlaying(false);
            p.seekTo(0);
          }
        });
        player.current = p;
        p.play();
        return;
      }
      if (player.current.playing) player.current.pause();
      else player.current.play();
    } catch {
      setFailed(true);
    }
  };

  return (
    <TouchableOpacity style={styles.voice} onPress={toggle} accessibilityRole="button" accessibilityLabel="Voice note">
      <Text style={[styles.voiceIcon, mine && styles.voiceMine]}>{playing ? '❚❚' : '▶'}</Text>
      <Text style={[styles.bodyText, mine && styles.voiceMine]}>
        {failed ? 'Could not play' : `Voice note${seconds ? ` · ${formatDuration(seconds)}` : ''}`}
      </Text>
    </TouchableOpacity>
  );
};

interface ThreadProps {
  navigation: NavigationProp<any>;
  route: RouteProp<{ ChatThread: { conversation: Conversation } }, 'ChatThread'>;
}

export const ChatThreadScreen: React.FC<ThreadProps> = ({ navigation, route }) => {
  const c = useTradeFairColors();
  const styles = useMemo(() => makeStyles(c), [c]);
  const conversation = route.params.conversation;
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [text, setText] = useState('');
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [chatPersist, setChatPersist] = useState<boolean | null>(null);
  const seen = useRef(new Set<string>());

  // Voice notes: 64 kbps AAC in an m4a, which both platforms record and the server accepts.
  const recorder = useAudioRecorder({ ...RecordingPresets.HIGH_QUALITY, bitRate: 64000 });
  const recState = useAudioRecorderState(recorder, 250);
  const [recording, setRecording] = useState(false);
  const stopping = useRef(false);

  const merge = useCallback(
    (incoming: ChatMessage[]) => {
      const fresh = incoming.filter((m) => !seen.current.has(m.id));
      if (fresh.length === 0) return;
      fresh.forEach((m) => seen.current.add(m.id));
      setMessages((prev) => [...prev, ...fresh].sort((a, b) => a.created_at.localeCompare(b.created_at)));
      apiService.markConversationRead(conversation.id);
    },
    [conversation.id],
  );

  const poll = useCallback(async () => {
    const res = await apiService.listMessages(conversation.id);
    if (res.success && res.data) merge(res.data);
    else if (!res.success) setError(res.error ?? 'Could not load messages.');
  }, [conversation.id, merge]);

  useEffect(() => {
    loadEntitlements().then((view) => setChatPersist(!!view?.features.includes('chat:persist')));
  }, []);

  useEffect(() => {
    poll();
    let stop = () => {};
    apiService
      .openChatSocket((m) => m.conversation_id === conversation.id && merge([m]))
      .then((close) => (stop = close));
    const timer = setInterval(poll, 8000);
    return () => {
      stop();
      clearInterval(timer);
    };
  }, [conversation.id, merge, poll]);

  const send = async () => {
    const body = text.trim();
    if (!body || sending) return;
    setSending(true);
    const res = await apiService.sendMessage(conversation.id, body);
    setSending(false);
    if (res.success && res.data) {
      setText('');
      setError(null);
      merge([res.data]);
    } else {
      setError(res.error ?? 'Message not sent.');
    }
  };

  const startRecording = async () => {
    const granted = await ensureMicrophonePermission({
      title: 'Microphone needed',
      message: 'Allow microphone access in Settings to send voice notes.',
    });
    if (!granted) return;
    try {
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      await recorder.prepareToRecordAsync();
      recorder.record();
      setRecording(true);
    } catch {
      Alert.alert('Could not start recording', 'Try again.');
    }
  };

  const finishRecording = useCallback(
    async (sendIt: boolean) => {
      if (stopping.current) return;
      stopping.current = true;
      const seconds = recState.durationMillis / 1000;
      try {
        await recorder.stop();
        await setAudioModeAsync({ allowsRecording: false });
        const uri = recorder.uri;
        setRecording(false);
        if (!sendIt || !uri) return;
        if (seconds < MIN_VOICE_SECONDS) {
          Alert.alert('Too short', 'Hold on a little longer to record a voice note.');
          return;
        }
        setSending(true);
        const up = await apiService.uploadVoiceNote(conversation.id, uri);
        const sent = up.success && up.data ? await apiService.sendMessage(conversation.id, null, up.data.id) : up;
        if (sent.success && 'data' in sent && sent.data) {
          merge([sent.data as ChatMessage]);
          setError(null);
        } else setError(sent.error ?? 'Voice note not sent.');
      } catch {
        setRecording(false);
        setError('Voice note not sent.');
      } finally {
        setSending(false);
        stopping.current = false;
      }
    },
    [conversation.id, merge, recorder, recState.durationMillis],
  );

  // Stop on its own at the limit, so a forgotten recording cannot run on.
  useEffect(() => {
    if (recording && recState.durationMillis / 1000 >= MAX_VOICE_SECONDS) finishRecording(true);
  }, [recording, recState.durationMillis, finishRecording]);

  const title = conversation.side === 'seller' ? conversation.buyer.name : conversation.business.name;
  return (
    <SafeAreaView style={styles.safe}>
      {/* Android thread header: emerald band, round back button, initial avatar with gold ring. */}
      <View style={[ci.band, { backgroundColor: c.primary }]}>
        <View style={ci.bandTop}>
          <TouchableOpacity onPress={() => navigation.goBack()} accessibilityRole="button" accessibilityLabel="Go back" style={ci.backBtn}>
            <MaterialIcons name="arrow-back" size={20} color="#FFFFFF" />
          </TouchableOpacity>
          <Text style={[ci.bandTitle, ci.flex]} numberOfLines={1}>{title}</Text>
          <View style={ci.threadAvatar}>
            <Text style={ci.threadAvatarText}>{(title || 'S').charAt(0).toUpperCase()}</Text>
          </View>
        </View>
      </View>
      {chatPersist === false ? (
        <View style={styles.ttlNote}>
          <Text style={styles.ttlNoteText}>
            Free chats clear after 5 hours. Chat Saver (₦4,000/month) keeps your history — see Plans & billing in your profile.
          </Text>
        </View>
      ) : null}
      <FlatList
        data={messages}
        keyExtractor={(m) => m.id}
        contentContainerStyle={styles.thread}
        renderItem={({ item }) =>
          item.kind === 'system' ? (
            <Text style={styles.system}>{item.body}</Text>
          ) : (
            <View style={[styles.bubble, item.sender_side === conversation.side ? styles.mine : styles.theirs, ci.bubbleShape, item.sender_side === conversation.side ? ci.bubbleMine : ci.bubbleTheirs]}>
              {item.listing ? (
                <Text style={styles.product}>
                  {item.listing.name}
                  {item.listing.retail_price_minor != null ? ` · ${formatNaira(item.listing.retail_price_minor / 100)}` : ''}
                </Text>
              ) : null}
              {item.kind === 'voice' && item.attachment ? (
                <VoiceBubble attachmentId={item.attachment.id} mine={item.sender_side === conversation.side} />
              ) : item.attachment ? (
                <Text style={styles.product}>Attachment: {item.attachment.filename}</Text>
              ) : null}
              {item.body ? <Text style={styles.bodyText}>{item.body}</Text> : null}
            </View>
          )
        }
      />
      {error ? <Text style={styles.error}>{error}</Text> : null}
      <KeyboardAvoidingView behavior={Platform.OS === 'ios' ? 'padding' : undefined}>
        {recording ? (
          <View style={styles.composer}>
            <Text style={[styles.flex, styles.recording]}>
              ● Recording {formatDuration(recState.durationMillis / 1000)} / {formatDuration(MAX_VOICE_SECONDS)}
            </Text>
            <TouchableOpacity onPress={() => finishRecording(false)} accessibilityRole="button">
              <Text style={styles.link}>Cancel</Text>
            </TouchableOpacity>
            <TouchableOpacity onPress={() => finishRecording(true)} accessibilityRole="button">
              <Text style={styles.link}>Send</Text>
            </TouchableOpacity>
          </View>
        ) : (
          <View style={[styles.composer, ci.composer, { backgroundColor: c.surface }]}>
            <TextInput
              style={[ci.pillInput, styles.flex, { backgroundColor: c.surfaceContainerLow ?? c.field, color: c.onSurface, borderColor: c.divider }]}
              value={text}
              onChangeText={setText}
              placeholder="Write a message..."
              placeholderTextColor={c.outline}
              maxLength={2000}
              multiline
            />
            {text.trim() ? (
              <TouchableOpacity onPress={send} disabled={sending} accessibilityRole="button" accessibilityLabel="Send message" style={[ci.goldBtn, sending && styles.dim]}>
                <MaterialIcons name="send" size={20} color="#201C00" />
              </TouchableOpacity>
            ) : (
              <TouchableOpacity
                onPress={startRecording}
                disabled={sending}
                accessibilityRole="button"
                accessibilityLabel="Record a voice note"
                style={[ci.goldBtn, sending && styles.dim]}
              >
                <MaterialIcons name="mic" size={20} color="#201C00" />
              </TouchableOpacity>
            )}
          </View>
        )}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
};

function makeStyles(colors: TradeFairColors) {
  return StyleSheet.create({
  safe: { flex: 1, backgroundColor: '#FFFFFF' },
  header: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', padding: 16 },
  title: { fontSize: 18, fontWeight: '700', color: colors.onSurface },
  link: { color: colors.primary, fontWeight: '600' },
  dim: { opacity: 0.4 },
  flex: { flex: 1 },
  center: { flex: 1, alignItems: 'center', justifyContent: 'center', gap: 12, padding: 24 },
  row: { flexDirection: 'row', alignItems: 'center', padding: 16, borderBottomWidth: 1, borderBottomColor: colors.outlineVariant },
  rowTitle: { fontSize: 15, fontWeight: '600', color: colors.onSurface },
  preview: { fontSize: 13, color: colors.onSurfaceVariant, marginTop: 2 },
  badge: { backgroundColor: colors.primary, borderRadius: 10, minWidth: 20, paddingHorizontal: 6, alignItems: 'center' },
  badgeText: { color: colors.onPrimary, fontSize: 12, fontWeight: '700' },
  empty: { textAlign: 'center', color: colors.onSurfaceVariant, marginTop: 40 },
  error: { color: '#B91C1C', textAlign: 'center', padding: 8 },
  ttlNote: { marginHorizontal: 16, marginBottom: 8, padding: 10, borderRadius: 10, backgroundColor: colors.primaryContainer },
  ttlNoteText: { fontSize: 12, color: colors.onPrimaryContainer, textAlign: 'center' },
  thread: { padding: 16, gap: 8 },
  system: { textAlign: 'center', color: colors.onSurfaceVariant, fontSize: 12 },
  bubble: { maxWidth: '80%', borderRadius: 14, padding: 10, gap: 4 },
  mine: { alignSelf: 'flex-end', backgroundColor: colors.primary },
  theirs: { alignSelf: 'flex-start', backgroundColor: '#F1F3F4' },
  bodyText: { fontSize: 15, color: colors.onSurface },
  product: { fontSize: 13, fontWeight: '700', color: colors.onSurface },
  voice: { flexDirection: 'row', alignItems: 'center', gap: 8 },
  voiceIcon: { fontSize: 16, color: colors.primary },
  voiceMine: { color: colors.onPrimary },
  recording: { color: '#B91C1C', fontWeight: '600' },
  composer: { flexDirection: 'row', alignItems: 'center', gap: 12, padding: 12, borderTopWidth: 1, borderTopColor: colors.outlineVariant },
  input: { borderWidth: 1, borderColor: colors.outlineVariant, borderRadius: 12, padding: 10, maxHeight: 100, color: colors.onSurface, textAlignVertical: 'top' },
  });
}
