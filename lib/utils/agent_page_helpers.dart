Map<String, dynamic> agentCadRevision(Map<dynamic, dynamic> variant) {
  final value = variant['revision_contract'] ?? variant['cad_revision'];
  return value is Map ? Map<String, dynamic>.from(value) : const {};
}

Map<String, dynamic> agentSpatialPartition(Map<dynamic, dynamic> variant) {
  final value = variant['spatial_partition'];
  if (value is! Map || value['schema'] != 'cad.spatial-partition.v1') {
    return const {};
  }
  return Map<String, dynamic>.from(value);
}

Map<String, dynamic> agentSpatialPartitionSummary(
  Map<dynamic, dynamic> variant,
) {
  final summary = agentSpatialPartition(variant)['summary'];
  return summary is Map ? Map<String, dynamic>.from(summary) : const {};
}

Map<String, dynamic> agentRouteOptimizationComparison(
  Map<dynamic, dynamic> planning,
) {
  final value = planning['route_optimization_comparison'];
  if (value is! Map ||
      value['schema'] != 'route-optimization-comparison.v1' ||
      value['status'] != 'advisory_ready' ||
      value['authority'] != 'advisory_only') {
    return const {};
  }
  return Map<String, dynamic>.from(value);
}

String agentPartitionZoneStatusLabel(String status) =>
    const <String, String>{
      'not_required': '无需施工',
      'pending': '待规划',
      'planning': '规划中',
      'planned': '待确认',
      'pending_confirmation': '待确认',
      'executing': '施工中',
      'paused': '已暂停',
      'completed': '已完成',
      'failed': '失败',
      'cancelled': '已取消',
    }[status] ??
    status;

Map<String, dynamic> agentCadRevisionDiff(Map<dynamic, dynamic> variant) {
  final revision = agentCadRevision(variant);
  final revisionDiff = revision['diff'];
  if (revisionDiff is Map && revisionDiff['geometry_diff'] is Map) {
    return Map<String, dynamic>.from(revisionDiff['geometry_diff'] as Map);
  }
  final legacy = variant['diff'];
  return legacy is Map ? Map<String, dynamic>.from(legacy) : const {};
}

Map<String, dynamic> agentCadRevisionPathImpact(Map<dynamic, dynamic> variant) {
  final revisionDiff = agentCadRevision(variant)['diff'];
  if (revisionDiff is Map && revisionDiff['path_impact'] is Map) {
    return Map<String, dynamic>.from(revisionDiff['path_impact'] as Map);
  }
  return const {};
}

Map<String, dynamic> agentReviewMap(Object? value) {
  return value is Map ? Map<String, dynamic>.from(value) : const {};
}

List<Map<String, dynamic>> agentReviewMapList(Object? value) {
  if (value is! List) return const [];
  return value.whereType<Map>().map(Map<String, dynamic>.from).toList();
}

List<String> agentReviewStringList(Object? value) {
  if (value is! List) return const [];
  return value
      .map((item) => item.toString().trim())
      .where((item) => item.isNotEmpty)
      .toList();
}
