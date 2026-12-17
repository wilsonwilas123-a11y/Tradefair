/**
 * TradeFair Home Workspace Screen
 *
 * Main dashboard showing business overview, quick actions, and recent activity
 */

import React, { useEffect, useState } from 'react';
import {
  View,
  Text,
  StyleSheet,
  ScrollView,
  TouchableOpacity,
  SafeAreaView,
  RefreshControl,
  Platform,
  useWindowDimensions,
} from 'react-native';
import { Button } from '@components/common';
import { colors, typography, spacing, borderRadius } from '@theme';
import { formatNaira, formatDate } from '@utils/format';
import { isIOS } from '@utils/platform';
import { createShadow } from '@utils/shadow';
import { MaterialIcons as Icon } from '@expo/vector-icons';
import type { NavigationProp } from '@react-navigation/native';

interface HomeWorkspaceScreenProps {
  navigation: NavigationProp<any>;
  businessName: string;
  businessId: string;
}

type MaterialIconName = React.ComponentProps<typeof Icon>['name'];

interface DashboardStats {
  todaySales: number;
  todayTransactions: number;
  lowStockItems: number;
  pendingDebts: number;
}

export const HomeWorkspaceScreen: React.FC<HomeWorkspaceScreenProps> = ({
  navigation,
  businessName,
  businessId,
}) => {
  const { width: windowWidth } = useWindowDimensions();
  const horizontalInset = windowWidth < 360 ? 16 : windowWidth >= 700 ? 32 : spacing.pageMargin;
  const contentMaxWidth = windowWidth >= 700 ? 760 : 560;
  const [refreshing, setRefreshing] = useState(false);
  const [stats, setStats] = useState<DashboardStats>({
    todaySales: 148500,
    todayTransactions: 23,
    lowStockItems: 5,
    pendingDebts: 3,
  });

  const onRefresh = async () => {
    setRefreshing(true);
    // TODO: Fetch fresh data from API
    setTimeout(() => setRefreshing(false), 1000);
  };

  const quickActions: Array<{
    id: string;
    title: string;
    icon: MaterialIconName;
    color: string;
    onPress: () => void;
  }> = [
    {
      id: 'record-sale',
      title: 'Record Sale',
      icon: 'point-of-sale',
      color: colors.primary,
      onPress: () => navigation.navigate('RecordSale'),
    },
    {
      id: 'inventory',
      title: 'Inventory',
      icon: 'inventory-2',
      color: colors.warning,
      onPress: () => {},
    },
    {
      id: 'debt-book',
      title: 'Debt Book',
      icon: 'book',
      color: colors.error,
      onPress: () => {},
    },
    {
      id: 'marketplace',
      title: 'Marketplace',
      icon: 'storefront',
      color: colors.primary,
      onPress: () => {},
    },
    {
      id: 'team',
      title: 'Invite team',
      icon: 'person-add',
      color: colors.primary,
      onPress: () => navigation.navigate('TeamInvite'),
    },
    {
      id: 'invitations',
      title: 'Invitations',
      icon: 'mail-outline',
      color: colors.warning,
      onPress: () => navigation.navigate('Invitations'),
    },
    {
      id: 'storefront',
      title: 'Storefront',
      icon: 'store',
      color: colors.primary,
      // Owner-only on the server. A manager who reaches this and saves gets a 403 with the reason;
      // the button is not the security boundary, the route is.
      onPress: () => navigation.navigate('Storefront'),
    },
  ];

  return (
    <SafeAreaView style={styles.safeArea}>
      {/* Header */}
      <View style={[styles.header, { paddingHorizontal: horizontalInset }]}>
        <View>
          <Text style={styles.greeting}>Welcome back</Text>
          <Text style={styles.businessName}>{businessName}</Text>
        </View>
        <TouchableOpacity style={styles.profileButton}>
          <Icon name="account-circle" size={32} color={colors.onSurfaceVariant} />
        </TouchableOpacity>
      </View>

      <ScrollView
        style={styles.scrollView}
        contentContainerStyle={[styles.scrollContent, { paddingHorizontal: horizontalInset, width: '100%', maxWidth: contentMaxWidth + horizontalInset * 2, alignSelf: 'center' }]}
        showsVerticalScrollIndicator={false}
        refreshControl={
          <RefreshControl refreshing={refreshing} onRefresh={onRefresh} />
        }
      >
        {/* Today's Summary Card */}
        <View style={styles.summaryCard}>
          <Text style={styles.cardTitle}>Today's Summary</Text>
          <Text style={styles.cardDate}>{formatDate(new Date(), 'long')}</Text>

          <View style={styles.salesRow}>
            <Text style={styles.salesAmount}>{formatNaira(stats.todaySales)}</Text>
            <View style={styles.badge}>
              <Text style={styles.badgeText}>{stats.todayTransactions} transactions</Text>
            </View>
          </View>

          <View style={styles.statsGrid}>
            <View style={styles.statItem}>
              <Icon name="trending-up" size={20} color={colors.primary} />
              <Text style={styles.statLabel}>Sales</Text>
              <Text style={styles.statValue}>{formatNaira(stats.todaySales)}</Text>
            </View>
            <View style={styles.statItem}>
              <Icon name="warning" size={20} color={colors.warning} />
              <Text style={styles.statLabel}>Low Stock</Text>
              <Text style={styles.statValue}>{stats.lowStockItems} items</Text>
            </View>
            <View style={styles.statItem}>
              <Icon name="receipt-long" size={20} color={colors.error} />
              <Text style={styles.statLabel}>Pending</Text>
              <Text style={styles.statValue}>{stats.pendingDebts} debts</Text>
            </View>
          </View>
        </View>

        {/* Quick Actions */}
        <View style={styles.section}>
          <Text style={styles.sectionTitle}>Quick Actions</Text>
          <View style={styles.quickActionsGrid}>
            {quickActions.map((action) => (
              <TouchableOpacity
                key={action.id}
                style={styles.actionCard}
                onPress={action.onPress}
                activeOpacity={0.7}
              >
                <View style={[styles.actionIcon, { backgroundColor: action.color }]}>
                  <Icon name={action.icon} size={24} color={colors.onPrimary} />
                </View>
                <Text style={styles.actionTitle}>{action.title}</Text>
              </TouchableOpacity>
            ))}
          </View>
        </View>

        {/* Recent Activity */}
        <View style={styles.section}>
          <View style={styles.sectionHeader}>
            <Text style={styles.sectionTitle}>Recent Activity</Text>
            <TouchableOpacity>
              <Text style={styles.seeAllText}>See all</Text>
            </TouchableOpacity>
          </View>

          <View style={styles.activityList}>
            <ActivityItem
              icon="shopping-cart"
              title="Sale Recorded"
              subtitle="₦45,000 • Rice (50kg bags)"
              time="2 hours ago"
            />
            <ActivityItem
              icon="inventory"
              title="Stock Added"
              subtitle="20 units • Frozen Chicken"
              time="5 hours ago"
            />
            <ActivityItem
              icon="payments"
              title="Payment Received"
              subtitle="₦30,000 • Customer: Chidi"
              time="Yesterday"
            />
          </View>
        </View>

        <View style={styles.bottomSpacer} />
      </ScrollView>
    </SafeAreaView>
  );
};

interface ActivityItemProps {
  icon: MaterialIconName;
  title: string;
  subtitle: string;
  time: string;
}

const ActivityItem: React.FC<ActivityItemProps> = ({ icon, title, subtitle, time }) => (
  <View style={styles.activityItem}>
    <View style={styles.activityIconContainer}>
      <Icon name={icon} size={20} color={colors.primary} />
    </View>
    <View style={styles.activityContent}>
      <Text style={styles.activityTitle}>{title}</Text>
      <Text style={styles.activitySubtitle}>{subtitle}</Text>
    </View>
    <Text style={styles.activityTime}>{time}</Text>
  </View>
);

const styles = StyleSheet.create({
  safeArea: {
    flex: 1,
    backgroundColor: Platform.select({
      ios: colors.surfaceContainerLow,
      android: colors.surfaceContainerLow,
    }),
  },
  header: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
    paddingHorizontal: spacing.pageMargin,
    paddingVertical: spacing.gutterLg,
    backgroundColor: colors.surface,
  },
  greeting: {
    ...typography.labelMd,
    color: colors.onSurfaceVariant,
  },
  businessName: {
    ...typography.titleLg,
    color: colors.onSurface,
  },
  profileButton: {
    padding: spacing.gutterXs,
  },
  scrollView: {
    flex: 1,
  },
  scrollContent: {
    padding: spacing.pageMargin,
    gap: spacing.gutterXl,
  },
  summaryCard: {
    backgroundColor: colors.surface,
    borderRadius: borderRadius.lg,
    padding: spacing.gutterLg,
    gap: spacing.gutterMd,
    ...createShadow(1),
  },
  cardTitle: {
    ...typography.labelLg,
    color: colors.onSurface,
  },
  cardDate: {
    ...typography.labelSm,
    color: colors.onSurfaceVariant,
  },
  salesRow: {
    flexDirection: 'row',
    alignItems: 'center',
    justifyContent: 'space-between',
    marginVertical: spacing.gutterSm,
  },
  salesAmount: {
    ...typography.displayLgMobile,
    color: colors.primary,
    fontVariant: ['tabular-nums'],
  },
  badge: {
    backgroundColor: colors.primaryContainer,
    paddingHorizontal: spacing.gutterMd,
    paddingVertical: spacing.gutterXs,
    borderRadius: borderRadius.full,
  },
  badgeText: {
    ...typography.labelSm,
    color: colors.onPrimaryContainer,
  },
  statsGrid: {
    flexDirection: 'row',
    gap: spacing.gutterMd,
    marginTop: spacing.gutterSm,
  },
  statItem: {
    flex: 1,
    backgroundColor: colors.surfaceContainerLow,
    borderRadius: borderRadius.md,
    padding: spacing.gutterMd,
    gap: spacing.gutterXs,
  },
  statLabel: {
    ...typography.labelSm,
    color: colors.onSurfaceVariant,
  },
  statValue: {
    ...typography.labelMd,
    color: colors.onSurface,
  },
  section: {
    gap: spacing.gutterMd,
  },
  sectionHeader: {
    flexDirection: 'row',
    justifyContent: 'space-between',
    alignItems: 'center',
  },
  sectionTitle: {
    ...typography.titleMd,
    color: colors.onSurface,
  },
  seeAllText: {
    ...typography.labelMd,
    color: colors.primary,
  },
  quickActionsGrid: {
    flexDirection: 'row',
    flexWrap: 'wrap',
    gap: spacing.gutterMd,
  },
  actionCard: {
    width: '47%',
    backgroundColor: colors.surface,
    borderRadius: borderRadius.lg,
    padding: spacing.gutterLg,
    gap: spacing.gutterSm,
    alignItems: 'center',
    ...createShadow(1),
  },
  actionIcon: {
    width: 56,
    height: 56,
    borderRadius: borderRadius.lg,
    alignItems: 'center',
    justifyContent: 'center',
  },
  actionTitle: {
    ...typography.labelMd,
    color: colors.onSurface,
    textAlign: 'center',
  },
  activityList: {
    backgroundColor: colors.surface,
    borderRadius: borderRadius.lg,
    overflow: 'hidden',
    ...createShadow(1),
  },
  activityItem: {
    flexDirection: 'row',
    alignItems: 'center',
    padding: spacing.gutterLg,
    gap: spacing.gutterMd,
    borderBottomWidth: 1,
    borderBottomColor: colors.outlineVariant,
  },
  activityIconContainer: {
    width: 40,
    height: 40,
    borderRadius: borderRadius.full,
    backgroundColor: colors.primaryContainer,
    alignItems: 'center',
    justifyContent: 'center',
  },
  activityContent: {
    flex: 1,
    gap: spacing.gutterXs,
  },
  activityTitle: {
    ...typography.labelMd,
    color: colors.onSurface,
  },
  activitySubtitle: {
    ...typography.labelSm,
    color: colors.onSurfaceVariant,
  },
  activityTime: {
    ...typography.labelSm,
    color: colors.onSurfaceVariant,
  },
  bottomSpacer: {
    height: spacing.gutterXl,
  },
});
