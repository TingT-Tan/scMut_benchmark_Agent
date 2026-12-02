a<-commandArgs(TRUE);source(a[1]);source(file.path(dirname(a[1]),'smartseq_plots.R'))
root<-a[2];t<-file.path(root,'tables');f<-file.path(root,'figures')
read<-function(n) read.delim(file.path(t,n),check.names=FALSE,na.strings=c('','NA','None'))
labels<-read('plot_reference_labels.tsv');perf<-read('patient_performance.tsv');counts<-read('count_summary.tsv')
if('mean_variant' %in% names(counts) && nrow(counts)) plot_smart_counts(counts,file.path(f,'variant_counts'))
if('reference_id' %in% names(perf)) for(i in seq_len(nrow(labels))) {
 ref<-labels$reference_id[i];label<-labels$label[i];df<-perf[perf$reference_id==ref,,drop=FALSE]
 if(!nrow(df)) next
 df<-df %>% transmute(Sample=sample,Tool=caller,Precision=precision,Sensitivity=recall,F_measure=f1)
 if(any(is.finite(df$Precision)&is.finite(df$Sensitivity))) {
  plot_smart_pr(df,label,file.path(f,paste0('reference_',i,'_PR')))
  excluded<-df[is.finite(df$Precision)&is.finite(df$Sensitivity)&(df$Precision>.8|df$Sensitivity>.8),]
  write.table(excluded,file.path(t,paste0('reference_',i,'_PR_outside_limits.tsv')),sep='\t',row.names=FALSE,quote=FALSE)
 }
 if(any(is.finite(df$F_measure))) {
  p<-plot_smart_f1(df,label,file.path(f,paste0('reference_',i,'_F1')))
  write.table(ggplot_build(p)$data[[2]],file.path(t,paste0('reference_',i,'_F1_jitter.tsv')),sep='\t',row.names=FALSE,quote=FALSE)
 }
 if(any(is.finite(df$Sensitivity))) {
  p<-plot_smart_recall(df,label,file.path(f,paste0('reference_',i,'_Recall')))
  write.table(ggplot_build(p)$data[[2]],file.path(t,paste0('reference_',i,'_Recall_jitter.tsv')),sep='\t',row.names=FALSE,quote=FALSE)
 }
}
j<-read('jaccard_mean.tsv')
if('jaccard' %in% names(j) && any(is.finite(j$jaccard))) {
 tools<-intersect(smart_order,unique(c(j$caller_a,j$caller_b)))
 mat<-matrix(NA_real_,length(tools),length(tools),dimnames=list(tools,tools))
 for(i in seq_len(nrow(j))) mat[j$caller_a[i],j$caller_b[i]]<-mat[j$caller_b[i],j$caller_a[i]]<-j$jaccard[i]
 plot_jaccard(mat,file.path(f,'jaccard_mean'),'Mean Jaccard Index Between Variant Callers')
}
d<-read('reference_sensitivity.tsv')
if('delta_f1_pp' %in% names(d) && any(is.finite(d$delta_f1_pp))) {
 ranking<-d %>% group_by(caller) %>% summarise(v=mean(f1_base,na.rm=TRUE),.groups='drop')
 lev<-ranking$caller[order(-ranking$v,match(ranking$caller,smart_order),na.last=TRUE)]
 ss<-d %>% group_by(caller) %>% summarise(N=sum(is.finite(delta_f1_pp)),Median_delta=median(delta_f1_pp,na.rm=TRUE),Q1=quantile(delta_f1_pp,.25,na.rm=TRUE),Q3=quantile(delta_f1_pp,.75,na.rm=TRUE),Mean_old=mean(f1_base,na.rm=TRUE),Mean_new=mean(f1_intersection,na.rm=TRUE),.groups='drop') %>% filter(N>0) %>% mutate(Tool=factor(caller,levels=rev(lev)))
 attr(ss,'reference_direction')<-paste(labels$label[labels$reference_id=='WES_GATK_FreeBayes_shared'],'−',labels$label[labels$reference_id=='WES_hap_PASS3'])
 write.table(ss,file.path(t,'reference_F1_change_plot_data.tsv'),sep='\t',quote=FALSE,row.names=FALSE)
 plot_smart_reference_f1(ss,file.path(f,'reference_F1_change'))
}
writeLines(capture.output(sessionInfo()),file.path(root,'provenance/R_session.txt'))
