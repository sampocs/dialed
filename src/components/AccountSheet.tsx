import React, { useEffect, useRef, useState } from 'react';
import { ActivityIndicator, Modal, Pressable, StyleSheet, Text, View } from 'react-native';
import { Ionicons } from '@expo/vector-icons';
import * as AppleAuthentication from 'expo-apple-authentication';
import { useApp } from '../context/AppContext';
import { syncStatusText } from '../sync/syncStatus';

// Keeps "2 min ago" current while the sheet stays open.
const CLOCK_TICK_MS = 30 * 1000;
const BUTTON_HEIGHT = 46;
const BUTTON_RADIUS = 12;

const SIGN_IN_FAILED = "Couldn't sign in. Try again.";
const OFFLINE_FAILED = "Couldn't reach the server. Try again when you're online.";
const DELETE_WARNING =
  'This permanently deletes your synced rounds from the server. Rounds on this device will be cleared too.';

const COLORS = {
  background: '#292929',
  card: '#3D3D3D',
  text: '#FFFFFF',
  muted: '#B0B0B0',
  accent: '#93C757',
  danger: '#FF3B30',
};

// Which inline confirmation (if any) replaces the account buttons.
type Confirm = { kind: 'none' } | { kind: 'signOut'; pending: number } | { kind: 'delete' };
const NO_CONFIRM: Confirm = { kind: 'none' };

interface AccountSheetProps {
  isOpen: boolean;
  onClose: () => void;
}

// Signed out: an invitation to back up. Signed in: who, sync status, and the ways out.
export function AccountSheet({ isOpen, onClose }: AccountSheetProps) {
  const { synced, sync, dismissSyncNotice } = useApp();
  const account = synced.account;

  const [confirm, setConfirm] = useState<Confirm>(NO_CONFIRM);
  const [error, setError] = useState<string | null>(null);
  const [isBusy, setIsBusy] = useState(false);
  const [now, setNow] = useState(() => new Date());

  // Async results can land after the sheet closed; they must not repopulate state the close just cleared.
  const isOpenRef = useRef(isOpen);
  isOpenRef.current = isOpen;

  useEffect(() => {
    if (!isOpen) {
      setConfirm(NO_CONFIRM);
      setError(null);
      return;
    }
    setNow(new Date());
    const timer = setInterval(() => setNow(new Date()), CLOCK_TICK_MS);
    return () => clearInterval(timer);
  }, [isOpen]);

  // Runs one account action with the buttons disabled; a failure shows `failureMessage` inline.
  const runAction = async (action: () => Promise<void>, failureMessage: string) => {
    setIsBusy(true);
    setError(null);
    try {
      await action();
    } catch {
      if (isOpenRef.current) setError(failureMessage);
    } finally {
      setIsBusy(false);
    }
  };

  const handleSignInWithApple = () => runAction(sync.signInWithApple, SIGN_IN_FAILED);
  const handleDevSignIn = () => runAction(sync.signInDev, SIGN_IN_FAILED);

  // Unsynced changes would be lost, so the first tap may turn into a confirmation instead.
  const handleSignOut = (force: boolean) =>
    runAction(async () => {
      const { blockedBy } = await sync.signOut(force);
      if (!isOpenRef.current) return;
      setConfirm(blockedBy > 0 ? { kind: 'signOut', pending: blockedBy } : NO_CONFIRM);
    }, OFFLINE_FAILED);

  const handleDeleteAccount = () =>
    runAction(async () => {
      await sync.deleteAccount();
      setConfirm(NO_CONFIRM);
    }, OFFLINE_FAILED);

  return (
    <Modal visible={isOpen} animationType="slide" presentationStyle="pageSheet" onRequestClose={onClose}>
      <View style={styles.sheet} testID="account-sheet">
        <View style={styles.headerRow}>
          <Text style={styles.title}>{account ? 'Account' : 'Back up and sync'}</Text>
          <Pressable onPress={onClose} hitSlop={12} testID="account-close" accessibilityLabel="Close">
            <Ionicons name="close" size={26} color={COLORS.accent} />
          </Pressable>
        </View>

        {synced.sync.notice && (
          <Pressable style={styles.notice} onPress={dismissSyncNotice} testID="sync-notice">
            <Text style={styles.noticeText}>{synced.sync.notice}</Text>
            <Ionicons name="close" size={16} color={COLORS.muted} />
          </Pressable>
        )}

        {account ? (
          <>
            <View style={styles.card}>
              <View style={styles.row}>
                <Text style={styles.rowLabel}>Signed in with Apple</Text>
                <Text style={styles.rowValue} numberOfLines={1}>
                  {account.email ?? 'Hidden email'}
                </Text>
              </View>
              <View style={[styles.row, styles.rowDivider]}>
                <Text style={styles.rowLabel}>Sync</Text>
                <Text style={styles.rowValue} testID="sync-status">
                  {syncStatusText(synced.sync, now)}
                </Text>
              </View>
            </View>

            {confirm.kind === 'none' && (
              <View style={styles.buttons}>
                <Pressable
                  style={styles.secondaryButton}
                  onPress={() => handleSignOut(false)}
                  disabled={isBusy}
                  testID="sign-out"
                >
                  <Text style={styles.secondaryButtonText}>Sign out</Text>
                </Pressable>
                <Pressable
                  style={styles.secondaryButton}
                  onPress={() => setConfirm({ kind: 'delete' })}
                  disabled={isBusy}
                  testID="delete-account"
                >
                  <Text style={[styles.secondaryButtonText, styles.dangerText]}>Delete account</Text>
                </Pressable>
              </View>
            )}

            {confirm.kind === 'signOut' && (
              <ConfirmBlock
                message={`${confirm.pending} ${confirm.pending === 1 ? 'change hasn’t' : 'changes haven’t'} synced and will be lost. Sign out anyway?`}
                confirmLabel="Sign out anyway"
                onConfirm={() => handleSignOut(true)}
                onCancel={() => setConfirm(NO_CONFIRM)}
                isBusy={isBusy}
                testID="confirm-sign-out"
              />
            )}

            {confirm.kind === 'delete' && (
              <ConfirmBlock
                message={DELETE_WARNING}
                confirmLabel="Delete account"
                onConfirm={handleDeleteAccount}
                onCancel={() => setConfirm(NO_CONFIRM)}
                isBusy={isBusy}
                testID="confirm-delete"
              />
            )}
          </>
        ) : (
          <>
            <Text style={styles.copy}>
              Sign in to keep your rounds on the server, so a new phone gets your history back.
            </Text>
            <AppleAuthentication.AppleAuthenticationButton
              buttonType={AppleAuthentication.AppleAuthenticationButtonType.SIGN_IN}
              buttonStyle={AppleAuthentication.AppleAuthenticationButtonStyle.WHITE}
              cornerRadius={BUTTON_RADIUS}
              style={styles.appleButton}
              onPress={handleSignInWithApple}
            />
            {__DEV__ && (
              <Pressable style={styles.secondaryButton} onPress={handleDevSignIn} disabled={isBusy} testID="dev-sign-in">
                <Text style={styles.secondaryButtonText}>Dev sign in</Text>
              </Pressable>
            )}
          </>
        )}

        {isBusy && <ActivityIndicator style={styles.spinner} color={COLORS.accent} />}
        {error && <Text style={styles.error}>{error}</Text>}
      </View>
    </Modal>
  );
}

function ConfirmBlock(props: {
  message: string;
  confirmLabel: string;
  onConfirm: () => void;
  onCancel: () => void;
  isBusy: boolean;
  testID: string;
}) {
  return (
    <View style={styles.confirm} testID={props.testID}>
      <Text style={styles.confirmText}>{props.message}</Text>
      <View style={styles.confirmButtons}>
        <Pressable style={[styles.secondaryButton, styles.flex]} onPress={props.onCancel} disabled={props.isBusy}>
          <Text style={styles.secondaryButtonText}>Cancel</Text>
        </Pressable>
        <Pressable
          style={[styles.dangerButton, styles.flex]}
          onPress={props.onConfirm}
          disabled={props.isBusy}
          testID={`${props.testID}-yes`}
        >
          <Text style={styles.dangerButtonText}>{props.confirmLabel}</Text>
        </Pressable>
      </View>
    </View>
  );
}

const styles = StyleSheet.create({
  sheet: { flex: 1, backgroundColor: COLORS.background, padding: 20, gap: 16 },
  headerRow: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', marginTop: 4 },
  title: { fontSize: 22, fontWeight: 'bold', color: COLORS.text },
  copy: { fontSize: 15, color: COLORS.muted, lineHeight: 21 },
  notice: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    backgroundColor: COLORS.card,
    borderRadius: BUTTON_RADIUS,
    padding: 12,
    gap: 8,
  },
  noticeText: { color: COLORS.text, flex: 1 },
  card: { backgroundColor: COLORS.card, borderRadius: BUTTON_RADIUS, paddingHorizontal: 14 },
  row: { flexDirection: 'row', justifyContent: 'space-between', alignItems: 'center', paddingVertical: 14, gap: 12 },
  rowDivider: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: '#555555' },
  rowLabel: { color: COLORS.text, fontSize: 15 },
  rowValue: { color: COLORS.muted, fontSize: 15, flexShrink: 1, textAlign: 'right' },
  buttons: { gap: 10 },
  appleButton: { height: BUTTON_HEIGHT, width: '100%' },
  secondaryButton: {
    height: BUTTON_HEIGHT,
    borderRadius: BUTTON_RADIUS,
    backgroundColor: COLORS.card,
    alignItems: 'center',
    justifyContent: 'center',
  },
  secondaryButtonText: { color: COLORS.text, fontSize: 16, fontWeight: '600' },
  dangerText: { color: COLORS.danger },
  dangerButton: {
    height: BUTTON_HEIGHT,
    borderRadius: BUTTON_RADIUS,
    backgroundColor: COLORS.danger,
    alignItems: 'center',
    justifyContent: 'center',
  },
  dangerButtonText: { color: COLORS.text, fontSize: 16, fontWeight: '600' },
  confirm: { gap: 12 },
  confirmText: { color: COLORS.text, fontSize: 15, lineHeight: 21 },
  confirmButtons: { flexDirection: 'row', gap: 10 },
  flex: { flex: 1 },
  spinner: { marginTop: 8 },
  error: { color: COLORS.danger, fontSize: 14 },
});
