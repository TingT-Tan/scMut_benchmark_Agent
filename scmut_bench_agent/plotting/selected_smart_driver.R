# Dispatch adapter 1.0.0. Fixed plot definitions are sourced unchanged.
a<-commandArgs(TRUE);source(a[1]);source(file.path(dirname(a[1]),'smartseq_plots.R'))
op<-a[2];root<-a[3];t<-file.path(root,'tables');f<-file.path(root,'figures')
read<-function(n) read.delim(file.path(t,n),check.names=FALSE,na.strings=c('','NA','None'))
labels<-read('plot_reference_labels.tsv');perf<-read('patient_performance.tsv')
if(op %in% c('plot_precision_recall','plot_f1')) for(i in seq_len(nrow(labels))) {
 ref<-labels$reference_id[i];label<-labels$label[i];df<-perf[perf$reference_id==ref,,drop=FALSE]
 df<-df %>% transmute(Sample=sample,Tool=caller,Precision=precision,Sensitivity=recall,F_measure=f1)
 if(op=='plot_precision_recall' && any(is.finite(df$Precision)&is.finite(df$Sensitivity))) plot_smart_pr(df,label,file.path(f,paste0('reference_',i,'_PR')))
 if(op=='plot_f1' && any(is.finite(df$F_measure))) plot_smart_f1(df,label,file.path(f,paste0('reference_',i,'_F1')))
}
if(op=='plot_jaccard') {
 j<-read('jaccard_mean.tsv');tools<-intersect(smart_order,unique(c(j$caller_a,j$caller_b)))
 if(length(tools)<2) stop('At least two callers required')
 mat<-matrix(NA_real_,length(tools),length(tools),dimnames=list(tools,tools))
 for(i in seq_len(nrow(j))) mat[j$caller_a[i],j$caller_b[i]]<-mat[j$caller_b[i],j$caller_a[i]]<-j$jaccard[i]
 plot_jaccard(mat,file.path(f,'jaccard_mean'),'Mean Jaccard Index Between Variant Callers')
}
if(op=='plot_reference_sensitivity') {
 d<-read('reference_sensitivity.tsv')
 if(!('delta_f1_pp' %in% names(d)) || !any(is.finite(d$delta_f1_pp))) stop('No defined paired reference changes')
 ranking<-d %>% group_by(caller) %>% summarise(v=mean(f1_base,na.rm=TRUE),.groups='drop')
 lev<-ranking$caller[order(-ranking$v,match(ranking$caller,smart_order),na.last=TRUE)]
 ss<-d %>% group_by(caller) %>% summarise(N=sum(is.finite(delta_f1_pp)),Median_delta=median(delta_f1_pp,na.rm=TRUE),Q1=quantile(delta_f1_pp,.25,na.rm=TRUE),Q3=quantile(delta_f1_pp,.75,na.rm=TRUE),Mean_old=mean(f1_base,na.rm=TRUE),Mean_new=mean(f1_intersection,na.rm=TRUE),.groups='drop') %>% filter(N>0) %>% mutate(Tool=factor(caller,levels=rev(lev)))
 attr(ss,'reference_direction')<-paste(labels$label[labels$reference_id=='WES_GATK_FreeBayes_shared'],'−',labels$label[labels$reference_id=='WES_hap_PASS3'])
 write.table(ss,file.path(t,'reference_F1_change_plot_data.tsv'),sep='\t',quote=FALSE,row.names=FALSE)
 plot_smart_reference_f1(ss,file.path(f,'reference_F1_change'))
}
