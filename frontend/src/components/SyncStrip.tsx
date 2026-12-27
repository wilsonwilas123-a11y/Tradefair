/**
 * The one visible sign that this device is holding unsynced money records.
 *
 * Deliberately calm and deliberately specific: "2 unsynced · oldest 4 min ago" tells a trader what
 * to do (get signal, or don't worry), where a red error banner would teach them to ignore banners.
 * Held entries — the ones a server refused for a reason retrying cannot fix, like stock going
 * negative — get their own wording, because those genuinely need a person.
 */
import React, { useEffect, useMemo, useState } from 'react';
import { StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { typography, useTradeFairColors } from '@theme';
import { countUnsynced, stalenessLabel, type OutboxOp } from '../utils/outbox';
import { flush, listOps, subscribe } from '../services/outbox';
import { apiService } from '../services/api';

interface Props {
  /** The business whose queue to show. Omit in buyer mode and pass `scope` instead. */
  businessId?: string;
  /**
   * Explicit queue owner, for entries that belong to an account rather than a shop - a buyer's
   * orders have no business id. Defaults to `businessId`.
   */
  scope?: string;
  /** Called when a replay finishes, to refresh the parent screen. */
  onSynced?: () => void;
}

export const SyncStrip: React.FC<Props> = ({ businessId, scope, onSynced }) => {
  const owner = scope ?? businessId;
  const colors = useTradeFairColors();
  const styles = useMemo(() => makeStyles(colors), [colors]);
  const [ops, setOps] = useState<OutboxOp[]>([]);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    let mounted = true;
    const refresh = () => {
      listOps(owner).then((queued) => {
        if (mounted) setOps(queued);
      });
    };
    refresh();
    const off = subscribe(refresh);
    return () => {
      mounted = false;
      off();
    };
  }, [owner]);

  const counts = countUnsynced(ops);
  const waiting = counts.pending ? ` · oldest ${stalenessLabel(counts.oldestAt, Date.now()) ?? 'now'}` : '';
  if (!counts.pending && !counts.held) return null;

  const syncNow = async () => {
    setBusy(true);
    const report = await flush(owner);
    setBusy(false);
    if (report.synced && onSynced) onSynced();
  };

  const firstHeld = ops.find((o) => o.state === 'held');

  return (
    <View
      style={[styles.strip, counts.held ? styles.stripHeld : null]}
      accessibilityLiveRegion="polite"
      accessibilityLabel={
        counts.held
          ? `${counts.held} unsynced item needs attention`
          : `${counts.pending} saved on this device, waiting to sync`
      }
    >
      <View style={styles.text}>
        <Text style={[typography.labelLg, { color: counts.held ? colors.onErrorContainer : colors.onWarningContainer }]}>
          {counts.held
            ? `${counts.held} unsynced — needs you`
            : `${counts.pending} saved on this device`}
        </Text>
        <Text style={[typography.bodySm, { color: counts.held ? colors.onErrorContainer : colors.onWarningContainer }]}>
          {counts.held
            ? firstHeld?.label ?? 'Open the item to fix it.'
            : `Waiting for a connection${waiting}`}
        </Text>
      </View>
      <TouchableOpacity onPress={syncNow} disabled={busy} style={styles.action} accessibilityRole="button">
        <Text style={[typography.labelMd, { color: counts.held ? colors.onErrorContainer : colors.onWarningContainer }]}>
          {busy ? 'Syncing…' : 'Sync now'}
        </Text>
      </TouchableOpacity>
    </View>
  );
};

const makeStyles = (colors: ReturnType<typeof useTradeFairColors>) =>
  StyleSheet.create({
    strip: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: 10,
      paddingHorizontal: 14,
      paddingVertical: 10,
      backgroundColor: colors.warningContainer,
    },
    stripHeld: { backgroundColor: colors.errorContainer },
    text: { flex: 1, gap: 1 },
    action: { paddingHorizontal: 12, paddingVertical: 6, borderRadius: 999, borderWidth: 1, borderColor: colors.outline },
  });
