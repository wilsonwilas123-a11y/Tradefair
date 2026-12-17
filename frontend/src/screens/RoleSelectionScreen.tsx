/**
 * TradeFair - Role Selection Screen
 *
 * First screen after onboarding. Lets a user choose how they want to use
 * TradeFair:
 *   - Business -> existing auth flow (Signup / Login)
 *   - Employee -> the same auth flow, remembered as a "join" intent so the app can land the
 *                  person on their invitations instead of pushing them to create a shop
 *   - Buyer    -> buyer-focused auth flow (BuyerSignup / BuyerLogin)
 */
import React, { useState } from 'react';
import { ScrollView, StyleSheet, Text, TouchableOpacity, View } from 'react-native';
import { SafeAreaView } from 'react-native-safe-area-context';
import type { ParamListBase } from '@react-navigation/native';
import type { NativeStackNavigationProp } from '@react-navigation/native-stack';
import { Ionicons } from '@expo/vector-icons';
import { fontFamily, maxFontSizeMultipliers } from '@theme';
import { useResponsive } from '@utils/scaling';
import { authPalette, TradeFairMark } from './auth/AuthShared';

const WHITE = '#FFFFFF';

interface RoleSelectionScreenProps {
  navigation: NativeStackNavigationProp<ParamListBase>;
  /** Reported upward so App can choose the post-auth landing screen. */
  onRoleSelected?: (role: Role) => void;
}

type Role = 'business' | 'employee' | 'buyer';

/**
 * Verbatim from the product spec, on two surfaces: here, before the person commits to signing up,
 * and on the inbox screen if they arrive with nothing pending. An employee cannot self-enrol, and
 * saying so only *after* they have filled in the form is how you end up with a queue of accounts
 * that think the app is broken.
 */
const JOIN_NOTE =
  'An owner must invite you before you can access their business workspace. You can still browse the marketplace with your personal profile.';

const ROLE_OPTIONS: {
  id: Role;
  title: string;
  tagline: string;
  description: string;
  icon: keyof typeof Ionicons.glyphMap;
  accent: string;
  surface: string;
}[] = [
  {
    id: 'business',
    title: 'Business',
    tagline: 'Sell & manage',
    description: 'Record sales, track stock and grow your shop on TradeFair.',
    icon: 'storefront-outline',
    accent: authPalette.green,
    surface: '#E1EFE9',
  },
  {
    id: 'employee',
    title: 'Work at a business',
    tagline: 'Join a team',
    description: 'Sign in with your own profile and accept an owner\'s invitation to their workspace.',
    icon: 'people-outline',
    accent: '#1D4ED8',
    surface: '#E4EAFB',
  },
  {
    id: 'buyer',
    title: 'Buyer',
    tagline: 'Shop & order',
    description: 'Shop from verified sellers across Nigeria and track your orders.',
    icon: 'bag-handle-outline',
    accent: '#4A3B38',
    surface: '#EDE6E4',
  },
];

export default function RoleSelectionScreen({ navigation, onRoleSelected }: RoleSelectionScreenProps) {
  const { scaleFont } = useResponsive();
  const styles = useStyles();
  const [selectedRole, setSelectedRole] = useState<Role | null>(null);

  const handleContinue = () => {
    if (!selectedRole) {
      return;
    }
    onRoleSelected?.(selectedRole);
    // navigate (not replace): the auth screen must keep this screen behind it,
    // otherwise the back button has nowhere to go ("GO_BACK was not handled").
    // 'employee' uses the business auth flow on purpose: staff are ordinary accounts that happen
    // to hold a membership, not a second kind of login.
    navigation.navigate(selectedRole === 'buyer' ? 'BuyerSignup' : 'Signup');
  };

  return (
    <SafeAreaView style={styles.safeArea}>
      <ScrollView
        style={styles.container}
        contentContainerStyle={styles.contentContainer}
        showsVerticalScrollIndicator={false}
        keyboardShouldPersistTaps="handled"
      >
        {/* Brand header */}
        <View style={styles.brandRow}>
          <TradeFairMark size={scaleFont(40)} />
          <View style={styles.brandCopy}>
            <Text style={styles.brandName} maxFontSizeMultiplier={maxFontSizeMultipliers.headlineMd}>
              TradeFair
            </Text>
            <Text style={styles.brandTagline} maxFontSizeMultiplier={maxFontSizeMultipliers.labelSm}>
              Business made simple
            </Text>
          </View>
        </View>

        {/* Intro */}
        <View style={styles.header}>
          <Text style={styles.headerTitle} maxFontSizeMultiplier={maxFontSizeMultipliers.headlineLg}>
            How will you use TradeFair?
          </Text>
          <Text style={styles.headerSubtitle} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
            Select the option that fits you best. You can always do both later.
          </Text>
        </View>

        {/* Role cards: the whole card is the tap target, the radio is only a visual */}
        <View style={styles.cardsContainer}>
          {ROLE_OPTIONS.map((role) => {
            const selected = selectedRole === role.id;
            return (
              <TouchableOpacity
                key={role.id}
                style={[styles.card, selected && styles.cardSelected]}
                onPress={() => setSelectedRole(role.id)}
                activeOpacity={0.85}
                accessibilityRole="radio"
                accessibilityState={{ checked: selected }}
                accessibilityLabel={`${role.title}. ${role.tagline}`}
              >
                <View style={[styles.cardIconWrap, { backgroundColor: role.surface }]}>
                  <Ionicons name={role.icon} size={scaleFont(26)} color={role.accent} />
                </View>

                <View style={styles.cardText}>
                  <View style={styles.cardTitleRow}>
                    <Text style={styles.cardTitle} maxFontSizeMultiplier={maxFontSizeMultipliers.titleMd}>
                      {role.title}
                    </Text>
                    <View style={[styles.taglinePill, { backgroundColor: role.surface }]}>
                      <Text
                        style={[styles.taglineText, { color: role.accent }]}
                        maxFontSizeMultiplier={maxFontSizeMultipliers.labelSm}
                      >
                        {role.tagline}
                      </Text>
                    </View>
                  </View>
                  <Text style={styles.cardDescription} maxFontSizeMultiplier={maxFontSizeMultipliers.bodyMd}>
                    {role.description}
                  </Text>
                </View>

                <View style={[styles.radio, selected && styles.radioSelected]}>
                  {selected && <View style={styles.radioDot} />}
                </View>
              </TouchableOpacity>
            );
          })}
        </View>

        {/* Shown only once 'Work at a business' is picked, so the expectation is set before the
            form is filled in rather than after. */}
        {selectedRole === 'employee' ? (
          <View style={styles.joinNote}>
            <Ionicons name="information-circle-outline" size={18} color="#1D4ED8" />
            <Text style={styles.joinNoteText}>{JOIN_NOTE}</Text>
          </View>
        ) : null}

        {/* Continue */}
        <TouchableOpacity
          style={[styles.continueButton, !selectedRole && styles.continueButtonDisabled]}
          onPress={handleContinue}
          disabled={!selectedRole}
          activeOpacity={0.82}
          accessibilityRole="button"
          accessibilityState={{ disabled: !selectedRole }}
        >
          <Text
            style={[styles.continueButtonText, !selectedRole && styles.continueButtonTextDisabled]}
            maxFontSizeMultiplier={maxFontSizeMultipliers.button}
          >
            Continue
          </Text>
          <Ionicons
            name="arrow-forward"
            size={scaleFont(18)}
            color={selectedRole ? WHITE : authPalette.muted}
          />
        </TouchableOpacity>
      </ScrollView>
    </SafeAreaView>
  );
}

// Custom hook (it calls useResponsive), so it is named useStyles and called
// at the top of the component, never conditionally.
function useStyles() {
  const { scale, verticalScale, scaleFont } = useResponsive();
  return StyleSheet.create({
    joinNote: {
      flexDirection: 'row',
      gap: 8,
      marginHorizontal: 4,
      marginTop: 14,
      padding: 14,
      borderRadius: 12,
      backgroundColor: '#E4EAFB',
    },
    joinNoteText: {
      flex: 1,
      fontSize: 13,
      lineHeight: 19,
      color: '#1E3A8A',
    },
    safeArea: {
      flex: 1,
      backgroundColor: WHITE,
    },
    container: {
      flex: 1,
      backgroundColor: WHITE,
    },
    contentContainer: {
      flexGrow: 1,
      paddingHorizontal: scale(24),
      paddingTop: verticalScale(16),
      paddingBottom: verticalScale(24),
      maxWidth: 440,
      alignSelf: 'center',
      width: '100%',
    },
    brandRow: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: scale(11),
    },
    brandCopy: {
      gap: 1,
    },
    brandName: {
      fontFamily: fontFamily.display,
      color: authPalette.ink,
      fontSize: scaleFont(21),
      lineHeight: scaleFont(25),
      fontWeight: '700',
      letterSpacing: -0.3,
    },
    brandTagline: {
      fontFamily: fontFamily.body,
      color: authPalette.muted,
      fontSize: scaleFont(13),
      lineHeight: scaleFont(16),
    },
    header: {
      marginTop: verticalScale(36),
      marginBottom: verticalScale(24),
    },
    headerTitle: {
      fontFamily: fontFamily.display,
      color: authPalette.ink,
      fontSize: scaleFont(28),
      lineHeight: scaleFont(35),
      fontWeight: '700',
      letterSpacing: -0.5,
      marginBottom: verticalScale(8),
    },
    headerSubtitle: {
      fontFamily: fontFamily.body,
      color: authPalette.muted,
      fontSize: scaleFont(15),
      lineHeight: scaleFont(22),
    },
    cardsContainer: {
      gap: verticalScale(14),
      marginBottom: verticalScale(28),
    },
    card: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: scale(14),
      backgroundColor: WHITE,
      borderRadius: scale(16),
      borderWidth: 1.5,
      borderColor: authPalette.border,
      paddingVertical: verticalScale(16),
      paddingHorizontal: scale(16),
    },
    cardSelected: {
      borderColor: authPalette.green,
    },
    cardIconWrap: {
      width: scale(52),
      height: scale(52),
      borderRadius: scale(14),
      alignItems: 'center',
      justifyContent: 'center',
    },
    cardText: {
      flex: 1,
      minWidth: 0,
      gap: verticalScale(4),
    },
    cardTitleRow: {
      flexDirection: 'row',
      alignItems: 'center',
      gap: scale(8),
      flexWrap: 'wrap',
    },
    cardTitle: {
      fontFamily: fontFamily.title,
      color: authPalette.ink,
      fontSize: scaleFont(17),
      lineHeight: scaleFont(22),
      fontWeight: '700',
    },
    taglinePill: {
      borderRadius: 999,
      paddingHorizontal: scale(9),
      paddingVertical: verticalScale(3),
    },
    taglineText: {
      fontFamily: fontFamily.label,
      fontSize: scaleFont(12),
      fontWeight: '600',
    },
    cardDescription: {
      fontFamily: fontFamily.body,
      color: authPalette.muted,
      fontSize: scaleFont(14),
      lineHeight: scaleFont(20),
    },
    // Visual radio is 24px. Before it was 44px, which looked oversized.
    radio: {
      width: 24,
      height: 24,
      borderRadius: 12,
      borderWidth: 2,
      borderColor: authPalette.line,
      alignItems: 'center',
      justifyContent: 'center',
    },
    radioSelected: {
      borderColor: authPalette.green,
    },
    radioDot: {
      width: 12,
      height: 12,
      borderRadius: 6,
      backgroundColor: authPalette.green,
    },
    continueButton: {
      marginTop: 'auto',
      minHeight: 54,
      borderRadius: 12,
      backgroundColor: authPalette.green,
      flexDirection: 'row',
      alignItems: 'center',
      justifyContent: 'center',
      gap: scale(9),
    },
    continueButtonDisabled: {
      backgroundColor: '#E8EBE8',
    },
    continueButtonText: {
      fontFamily: fontFamily.headline,
      color: WHITE,
      fontSize: scaleFont(16),
      fontWeight: '700',
    },
    continueButtonTextDisabled: {
      color: authPalette.muted,
    },
  });
}
