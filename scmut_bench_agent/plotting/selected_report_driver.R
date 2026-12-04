# Selected saved-result adapter; original pipeline driver with missing-count guard only.
args <- commandArgs(TRUE)
source(args[1])
root <- args[2]; t <- file.path(root, 'tables'); f <- file.path(root, 'figures')
read <- function(n) read.delim(file.path(t,n), check.names=FALSE)
scope_title <- if(file.exists(file.path(t,'plot_scope.tsv'))) paste0('(cell type: ',read('plot_scope.tsv')$cell_type[1],')') else '(pool level)'
counts <- read('variant_counts.tsv')
if(nrow(counts)>0) {
 plot_variant_counts(counts,file.path(f,'variant_counts'))
 plot_variant_counts_summary(counts,file.path(f,'variant_counts_summary'))
}
perf <- read('plot_performance.tsv')
if ('Reference' %in% names(perf)) for(ref in unique(perf$Reference)) {
  df <- perf[perf$Reference==ref,]
  if (!any(is.finite(df$Precision) & is.finite(df$Sensitivity)) && !any(is.finite(df$F_measure))) {
    writeLines("Skipped: no defined performance metrics",file.path(t,paste0(ref,"_pairwise_status.txt")))
    next
  }
  plot_precision_recall(df,ref,file.path(f,paste0(ref,'_PR')))
  p <- plot_f1(df,ref,file.path(f,paste0(ref,'_F1')))
  write.table(ggplot_build(p)$data[[2]],file.path(t,paste0(ref,'_jitter.tsv')),sep='\t',quote=FALSE,row.names=FALSE)
  s <- plot_f1_pairwise(df,file.path(f,paste0(ref,'_pairwise')))
  writeLines(if(is.character(s)) s else 'Enabled',file.path(t,paste0(ref,'_pairwise_status.txt')))
}
j <- read('jaccard_mean.tsv')
if (all(c('caller_a','caller_b','jaccard') %in% names(j))) {
  tools <- intersect(tool_order,unique(c(j$caller_a,j$caller_b)))
  mat <- function(d,cs) {
    m <- matrix(NA_real_,length(tools),length(tools),dimnames=list(tools,tools))
    for(i in seq_len(nrow(d))) {
      m[d$caller_a[i],d$caller_b[i]] <- d$jaccard[i]
      m[d$caller_b[i],d$caller_a[i]] <- d$jaccard[i]
    }
    for(z in tools) m[z,z] <- if(any(cs$n[cs$tool==z]>0)) 1 else NA_real_
    m
  }
  if (any(is.finite(j$jaccard))) plot_jaccard(mat(j,counts),file.path(f,'jaccard_mean'),paste('Mean Jaccard Index Between Variant Callers',scope_title))
  raw <- read('jaccard_by_sample.tsv')
  for(s in unique(raw$sample)) {
    if (!grepl('^[A-Za-z0-9][A-Za-z0-9_.+ -]*$',s)) stop('Unsafe sample name for figure filename')
    d <- raw[raw$sample==s,]
    if(any(is.finite(d$jaccard))) plot_jaccard(mat(d,counts[counts$Sample==s,]),file.path(f,'per_sample',paste0(s,'_jaccard')),paste('Jaccard -',s))
  }
}
d <- read('plot_sensitivity.tsv')
if ('Delta' %in% names(d)) {
  d$Tool <- factor(d$Tool,levels=rev(tool_order))
  d$Metric <- factor(d$Metric,levels=c('Precision','Recall','F1'))
  ss <- d %>% filter(!is.na(Delta)) %>% group_by(Tool,Metric) %>% summarise(N=n(),Median=median(Delta),Q1=quantile(Delta,.25),Q3=quantile(Delta,.75),.groups='drop')
  write.table(ss,file.path(t,'delta_median_IQR.tsv'),sep='\t',row.names=FALSE,quote=FALSE)
  attr(ss,'reference_direction')<-if('Direction' %in% names(d)) unique(d$Direction)[1] else NULL
  if(nrow(ss)) plot_reference_sensitivity(ss,length(unique(d$Sample)),file.path(f,'reference_sensitivity'))
  r <- read('plot_ranks.tsv')
  if ('Rank' %in% names(r)) {
    r$Tool <- factor(r$Tool,levels=tool_order)
    r$Sample <- factor(r$Sample,levels=rev(unique(r$Sample)))
    r$Reference <- factor(r$Reference,levels=unique(r$Reference))
    plot_reference_rank(r,file.path(f,'reference_ranks'))
  }
}
writeLines(capture.output(sessionInfo()),file.path(root,'provenance/R_session.txt'))
