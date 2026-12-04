// Copyright 2023 Canonical Ltd.
//
// This program is free software: you can redistribute it and/or modify
// it under the terms of the GNU General Public License version 3, as
// published by the Free Software Foundation.
// This program is distributed in the hope that it will be useful,
// but WITHOUT ANY WARRANTY; without even the implied warranty of
// MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
// GNU General Public License for more details.
// You should have received a copy of the GNU General Public License
// along with this program.  If not, see <https://www.gnu.org/licenses/>.
//
// SPDX-FileCopyrightText: Copyright 2023 Canonical Ltd.
// SPDX-License-Identifier: GPL-3.0-only

import 'package:dartx/dartx.dart';
import 'package:dio/dio.dart';
import 'package:flutter/material.dart';
import 'package:go_router/go_router.dart';

import 'helpers.dart';
import 'models/family_name.dart';
import 'frontend_config.dart';
import 'ui/artefact_page/artefact_page.dart';
import 'ui/dashboard/dashboard.dart';
import 'ui/issue_page/issue_page.dart';
import 'ui/issues_page/issues_page.dart';
import 'ui/login.dart';
import 'ui/notifications_page/notifications_page.dart';
import 'ui/reruns_page/reruns_page.dart';
import 'ui/respin_page/respin_page.dart';
import 'ui/skeleton.dart';
import 'ui/test_results_page/test_results_page.dart';
import 'utils/dio.dart';

// We create a separate Dio instance for auth checks
// because routing runs outside a Riverpod provider context,
// unlike the general API provider
final _authCheckDio = createConfiguredDio();

final appRouter = GoRouter(
  redirect: (context, state) async {
    if (!frontendConfig.requireAuthentication) {
      return null;
    }

    // This will make a network request to the backend API every time
    // a redirect is evaluated. If this becomes an issue, we can consider caching the auth status
    final isAuthenticated = await _isUserAuthenticated();

    return getAuthenticationRedirect(
      requireAuthentication: frontendConfig.requireAuthentication,
      isAuthenticated: isAuthenticated,
      destinationUri: state.uri,
    );
  },
  routes: [
    GoRoute(
      path: AppRoutes.login,
      pageBuilder: (_, state) => NoTransitionPage(
        child: LoginPromptPage(
          returnTo: sanitizeReturnPath(
            state.uri.queryParameters[AppRoutes.returnToQueryParameter],
          ),
        ),
      ),
    ),
    GoRoute(
      path: '/',
      redirect: (context, state) => frontendConfig.tabs.isNotEmpty
          ? '/${frontendConfig.tabs.first}'
          : AppRoutes.testResults,
    ),
    ShellRoute(
      builder: (_, __, dashboard) => Skeleton(
        body: dashboard,
      ),
      routes: [
        GoRoute(
          path: AppRoutes.snaps,
          pageBuilder: (_, __) => const NoTransitionPage(
            child: Dashboard(),
          ),
        ),
        GoRoute(
          path: '${AppRoutes.snaps}/:artefactId',
          pageBuilder: (context, state) => NoTransitionPage(
            child: ArtefactPage(
              artefactId: int.parse(state.pathParameters['artefactId']!),
            ),
          ),
        ),
        GoRoute(
          path: AppRoutes.debs,
          pageBuilder: (_, __) => const NoTransitionPage(
            child: Dashboard(),
          ),
        ),
        GoRoute(
          path: '${AppRoutes.debs}/:artefactId',
          pageBuilder: (context, state) => NoTransitionPage(
            child: ArtefactPage(
              artefactId: int.parse(state.pathParameters['artefactId']!),
            ),
          ),
        ),
        GoRoute(
          path: AppRoutes.charms,
          pageBuilder: (_, __) => const NoTransitionPage(
            child: Dashboard(),
          ),
        ),
        GoRoute(
          path: '${AppRoutes.charms}/:artefactId',
          pageBuilder: (context, state) => NoTransitionPage(
            child: ArtefactPage(
              artefactId: int.parse(state.pathParameters['artefactId']!),
            ),
          ),
        ),
        GoRoute(
          path: AppRoutes.images,
          pageBuilder: (_, __) => const NoTransitionPage(
            child: Dashboard(),
          ),
        ),
        GoRoute(
          path: '${AppRoutes.images}/:artefactId',
          pageBuilder: (context, state) => NoTransitionPage(
            child: ArtefactPage(
              artefactId: int.parse(state.pathParameters['artefactId']!),
            ),
          ),
        ),
        GoRoute(
          path: AppRoutes.solutions,
          pageBuilder: (_, __) => const NoTransitionPage(
            child: Dashboard(),
          ),
        ),
        GoRoute(
          path: '${AppRoutes.solutions}/:artefactId',
          pageBuilder: (context, state) => NoTransitionPage(
            child: ArtefactPage(
              artefactId: int.parse(state.pathParameters['artefactId']!),
            ),
          ),
        ),
        GoRoute(
          path: AppRoutes.testResults,
          pageBuilder: (_, __) => const NoTransitionPage(
            child: TestResultsPage(),
          ),
        ),
        GoRoute(
          path: '/issues',
          pageBuilder: (_, __) => const NoTransitionPage(
            child: IssuesPage(),
          ),
        ),
        GoRoute(
          path: '/issues/:issueId',
          pageBuilder: (context, state) => NoTransitionPage(
            child: IssuePage(
              issueId: int.parse(state.pathParameters['issueId']!),
            ),
          ),
        ),
        GoRoute(
          path: AppRoutes.reruns,
          pageBuilder: (_, __) => const NoTransitionPage(
            child: RerunsPage(),
          ),
        ),
        GoRoute(
          path: AppRoutes.respin,
          pageBuilder: (_, state) {
            final release = state.uri.queryParameters['release'] ?? '';
            return NoTransitionPage(
              child: RespinPage(key: ValueKey(release), release: release),
            );
          },
        ),
        GoRoute(
          path: '/notifications',
          pageBuilder: (_, __) => const NoTransitionPage(
            child: NotificationsPage(),
          ),
        ),
      ],
    ),
  ],
);

Future<bool> _isUserAuthenticated() async {
  try {
    final response = await _authCheckDio.get('/v1/users/me');
    return response.data != null;
  } on DioException catch (_) {
    // Fail closed: if auth status cannot be determined, treat as unauthenticated.
    return false;
  }
}

String? getAuthenticationRedirect({
  required bool requireAuthentication,
  required bool isAuthenticated,
  required Uri destinationUri,
}) {
  if (!requireAuthentication) {
    return null;
  }

  if (!isAuthenticated && destinationUri.path != AppRoutes.login) {
    final localReturnTo = destinationUri.toString();
    return Uri(
      path: AppRoutes.login,
      queryParameters: {
        AppRoutes.returnToQueryParameter: localReturnTo,
      },
    ).toString();
  }

  if (isAuthenticated && destinationUri.path == AppRoutes.login) {
    return sanitizeReturnPath(
      destinationUri.queryParameters[AppRoutes.returnToQueryParameter],
    );
  }

  return null;
}

enum SortDirection {
  asc,
  desc,
}

class CommonQueryParameters {
  static const searchQuery = 'q';
  static const sortBy = 'sortBy';
  static const sortDirection = 'direction';
  static const attachmentRule = 'attachmentRule';
}

// TODO: Remove family-specific routes
class AppRoutes {
  static const login = '/login';
  static const returnToQueryParameter = 'returnTo';
  static const snaps = '/snaps';
  static const debs = '/debs';
  static const charms = '/charms';
  static const images = '/images';
  static const solutions = '/solutions';
  static const testResults = '/test-results';
  static const reruns = '/reruns';
  static const respin = '/respin';

  static Uri uriFromContext(BuildContext context) =>
      GoRouterState.of(context).uri;

  static FamilyName familyFromUri(Uri uri) {
    final path = uri.path;

    if (path.startsWith(snaps)) return FamilyName.snap;
    if (path.startsWith(debs)) return FamilyName.deb;
    if (path.startsWith(charms)) return FamilyName.charm;
    if (path.startsWith(images)) return FamilyName.image;
    if (path.startsWith(solutions)) return FamilyName.solution;

    throw Exception('Unknown route: $path');
  }

  static int artefactIdFromUri(Uri uri) {
    if (isArtefactPage(uri)) return uri.pathSegments[1].toInt();

    throw Exception('$uri isn\'t an artefact page');
  }

  static bool isDashboardPage(Uri uri) =>
      {snaps, debs, charms, images, solutions}.contains(uri.path);

  static bool isTestResultsPage(Uri uri) => uri.path == testResults;

  static bool isArtefactPage(Uri uri) =>
      (uri.path.contains(AppRoutes.snaps) ||
          uri.path.contains(AppRoutes.debs) ||
          uri.path.contains(AppRoutes.charms) ||
          uri.path.contains(AppRoutes.images) ||
          uri.path.contains(AppRoutes.solutions)) &&
      uri.pathSegments.length == 2;

  static bool isIssuePage(Uri uri) =>
      uri.pathSegments.length == 2 && uri.pathSegments[0] == 'issues';

  static int issueIdFromUri(Uri uri) {
    if (isIssuePage(uri)) return int.parse(uri.pathSegments[1]);
    throw Exception('$uri isn\'t an issue page');
  }

  static bool isIssuesPage(Uri uri) => uri.path == '/issues';
}

String getArtefactPagePathForFamily(
  FamilyName family,
  int artefactId, {
  int? testExecutionId,
  int? testResultId,
}) {
  var path = '/$artefactId';

  switch (family) {
    case FamilyName.deb:
      path = AppRoutes.debs + path;
      break;
    case FamilyName.snap:
      path = AppRoutes.snaps + path;
      break;
    case FamilyName.charm:
      path = AppRoutes.charms + path;
      break;
    case FamilyName.image:
      path = AppRoutes.images + path;
      break;
    case FamilyName.solution:
      path = AppRoutes.solutions + path;
      break;
  }

  if (testExecutionId != null || testResultId != null) {
    final queryParams = <String, String>{};
    if (testExecutionId != null) {
      queryParams['testExecutionId'] = testExecutionId.toString();
    }
    if (testResultId != null) {
      queryParams['testResultId'] = testResultId.toString();
    }
    final uri = Uri(path: path, queryParameters: queryParams);
    path = uri.toString();
  }

  return path;
}

// TODO(raul): remove family-specific logic later in TO-416.
String? getArtefactPagePathForFamilyString(
  String family,
  int artefactId, {
  int? testExecutionId,
  int? testResultId,
}) {
  FamilyName? familyName;
  for (final candidate in FamilyName.values) {
    if (candidate.name == family) {
      familyName = candidate;
      break;
    }
  }
  if (familyName == null) return null;

  return getArtefactPagePathForFamily(
    familyName,
    artefactId,
    testExecutionId: testExecutionId,
    testResultId: testResultId,
  );
}

String getArtefactPagePath(
  BuildContext context,
  int artefactId, {
  int? testExecutionId,
  int? testResultId,
}) {
  final uri = AppRoutes.uriFromContext(context);
  final family = AppRoutes.familyFromUri(uri);
  return getArtefactPagePathForFamily(
    family,
    artefactId,
    testExecutionId: testExecutionId,
    testResultId: testResultId,
  );
}

void navigateToArtefactPage(
  BuildContext context,
  int artefactId, {
  int? testExecutionId,
  int? testResultId,
}) {
  final path = getArtefactPagePath(
    context,
    artefactId,
    testExecutionId: testExecutionId,
    testResultId: testResultId,
  );
  context.go(path);
}

void navigateToIssuePage(
  BuildContext context,
  int issueId, {
  int? attachmentRuleId,
}) {
  final path = attachmentRuleId != null
      ? Uri(
          path: '/issues/$issueId',
          queryParameters: {
            CommonQueryParameters.attachmentRule: attachmentRuleId.toString(),
          },
        ).toString()
      : '/issues/$issueId';
  context.go(path);
}
